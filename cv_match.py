"""Optional CV-match scoring via any OpenAI-compatible provider.

Off by default. It NEVER fabricates a score:
- no API key configured  -> honest error
- no CV text provided    -> honest error
- provider unreachable   -> honest error
The key comes only from the environment / .env, is never printed, and is
redacted from every log line and error message.
"""
import json
import os
import urllib.request
import urllib.error

from util import redact


class CvMatchError(Exception):
    pass


def is_configured():
    return bool(os.environ.get("OPENAI_API_KEY"))


def score_cv(job, cv_text):
    """Return {'score': int 0-100, 'reasons': [...]} from the provider.
    Raises CvMatchError with an honest message when scoring is impossible."""
    if not is_configured():
        raise CvMatchError(
            "CV-match is not configured: set OPENAI_API_KEY (and optionally "
            "OPENAI_BASE_URL / OPENAI_MODEL) in .env to enable it. "
            "No score was generated."
        )
    if not cv_text or not cv_text.strip():
        raise CvMatchError(
            "No CV text provided. Paste your CV text to get a match score. "
            "No score was generated."
        )
    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1")
    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    prompt = (
        "You are scoring how well a candidate's CV matches a job listing.\n"
        "Reply with ONLY a JSON object: {\"score\": <0-100 integer>, "
        "\"reasons\": [<up to 4 short strings>]}.\n\n"
        f"JOB TITLE: {job.get('title','')}\n"
        f"COMPANY: {job.get('company','')}\n"
        f"LOCATION: {job.get('location','')}\n"
        f"DESCRIPTION: {job.get('description','')}\n\n"
        f"CV TEXT:\n{cv_text[:8000]}"
    )
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
    }).encode("utf-8")
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise CvMatchError(redact(f"AI provider returned HTTP {e.code}. "
                                   "No score was generated."))
    except Exception as e:
        raise CvMatchError(redact(f"AI provider unreachable "
                                   f"({type(e).__name__}). "
                                   "No score was generated."))
    try:
        content = data["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        score = int(parsed["score"])
        reasons = [str(r) for r in parsed.get("reasons", [])][:4]
    except Exception:
        raise CvMatchError("AI provider returned an unreadable response. "
                           "No score was generated.")
    if not 0 <= score <= 100:
        raise CvMatchError("AI provider returned an out-of-range score. "
                           "No score was generated.")
    return {"score": score, "reasons": reasons, "model": model}
