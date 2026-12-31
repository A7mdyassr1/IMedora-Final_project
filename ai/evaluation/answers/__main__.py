"""Ask a running TEST backend the questions, or check saved answers.

    python -m ai.evaluation.answers ask <out.jsonl>       IMEDORA_TEST_API, IMEDORA_TEST_EMAIL (with {role}) and
                                                          IMEDORA_TEST_PASSWORD come from the environment
    python -m ai.evaluation.answers check <answers.jsonl>

Never point `ask` at a system with real hospital data: the answers are saved as they are."""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from ai.evaluation.answers.checks import problems

HERE = Path(__file__).parent


def questions():
    return [q for name in ("questions", "held_out") for q in json.loads((HERE / f"{name}.json").read_text("utf-8"))]


def _post(path, body, token=None):
    headers = {"content-type": "application/json", **({"authorization": f"Bearer {token}"} if token else {})}
    request = urllib.request.Request(os.environ["IMEDORA_TEST_API"].rstrip("/") + path, json.dumps(body).encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=130) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, {}


def ask(out):
    tokens = {}
    with open(out, "w", encoding="utf-8", newline="\n") as file:
        for q in questions():
            if q["role"] not in tokens:
                login = {"email": os.environ["IMEDORA_TEST_EMAIL"].format(role=q["role"]),
                         "password": os.environ["IMEDORA_TEST_PASSWORD"]}
                tokens[q["role"]] = _post("/auth/login", login)[1]["access_token"]
            body = {"question": q["q"], "history": [], "structured_notice": True}
            started = time.time()
            status, answer = _post("/ai/chat", body, tokens[q["role"]])
            if status == 429:  # the per-user limit of the backend
                time.sleep(61)
                started = time.time()
                status, answer = _post("/ai/chat", body, tokens[q["role"]])
            row = {"id": q["id"], "seconds": round(time.time() - started, 1), "status": status, "answer": answer}
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
            file.flush()


def check(path):
    by_id, bad = {q["id"]: q for q in questions()}, 0
    for line in Path(path).read_text("utf-8").splitlines():
        row = json.loads(line)
        found = problems(by_id[row["id"]], row["answer"]) if row["status"] == 200 else [f"HTTP {row['status']}"]
        bad += bool(found)
        print(row["id"], row["seconds"], "OK" if not found else "; ".join(found))
    return bad


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(ask(sys.argv[2]) if sys.argv[1] == "ask" else check(sys.argv[2]))
