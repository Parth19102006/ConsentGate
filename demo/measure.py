"""Reproduce P9 measurements against the synthetic fixture on a trusted local host."""

import asyncio
import json
import math
import platform
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from statistics import median
from time import perf_counter
from typing import Any

import httpx
from backend.app.models import Finding, ScanRun
from backend.app.scanner.service import scan
from demo.dashboard import workspace
from demo.evaluate import evaluate
from demo.identities import Identities
from demo.lending_api import DEMO
from demo.runner import demo_database, loopback_server, private_service
from sqlalchemy import select

SAMPLES = 24
WARMUP = 2
PATH = "/loans/subject-02"
MARKERS = (
    "Demo Applicant B",
    "ABCDE0000X",
    "Synthetic review",
    "0000000000",
    "pending",
)


def require(ok: bool, check: str) -> None:
    if not ok:
        raise RuntimeError(check)


def discovery() -> dict[str, object]:
    truth = json.loads((DEMO / "fixtures/baseline.json").read_bytes())
    ids = Identities()
    tp = fp = fn = complete = 0
    report: dict[str, object] = {}
    with private_service(ids.scanner) as port:
        origin = f"http://127.0.0.1:{port}"
        with demo_database(ids, origin) as db:
            cases = asyncio.run(
                scan(
                    db,
                    origin=origin,
                    scanner_token=ids.scanner,
                    cases=(DEMO / "cases/loans.json").read_bytes(),
                    spec=(DEMO / "openapi/lending.json").read_bytes(),
                )
            )
            for case in cases:
                expected = truth[case.case_id]
                require(
                    case.status == expected["status"]
                    and case.reason == expected["reason"],
                    "Unexpected case status",
                )
                if case.status == "incomplete":
                    report[case.case_id] = {
                        "status": case.status,
                        "reason": case.reason,
                    }
                    continue
                complete += 1
                rows = list(
                    db.scalars(select(Finding).where(Finding.run_id == case.run_id))
                )
                actual = {tuple(f.path) for f in rows if f.discrepancy == "extra"}
                planted = {tuple(path) for path in expected["paths"]}
                tp += len(planted & actual)
                fp += len(actual - planted)
                fn += len(planted - actual)
                run = db.get(ScanRun, case.run_id)
                coverage = run.coverage if run else None
                if not coverage:
                    raise RuntimeError("Missing coverage")
                shapes = json.dumps(coverage)
                require(
                    not any(marker in shapes for marker in MARKERS), "Unsafe coverage"
                )
                report[case.case_id] = {
                    "status": case.status,
                    "observed": len(actual),
                    "finding_rows": len(rows),
                    "planted": len(planted),
                }
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp),
        "recall": tp / (tp + fn),
        "complete": complete,
        "cases": report,
    }


def stats(samples: list[float]) -> dict[str, float]:
    return {
        "p50_ms": round(median(samples) * 1000, 3),
        "p95_ms": round(sorted(samples)[math.ceil(0.95 * len(samples)) - 1] * 1000, 3),
    }


def benchmark(
    direct: Callable[[], None], proxied: Callable[[], None]
) -> dict[str, object]:
    raw: list[float] = []
    protected: list[float] = []
    for index in range(WARMUP + SAMPLES):
        pair = [(direct, raw), (proxied, protected)]
        if index % 2:
            pair.reverse()
        for request, samples in pair:
            start = perf_counter()
            request()
            elapsed = perf_counter() - start
            if index >= WARMUP:
                samples.append(elapsed)
    return {
        "pairs": SAMPLES,
        "warmup_pairs": WARMUP,
        "concurrency": 1,
        "direct": {**stats(raw), "requests_per_second": round(SAMPLES / sum(raw), 3)},
        "gateway": {
            **stats(protected),
            "requests_per_second": round(SAMPLES / sum(protected), 3),
        },
        "paired_difference": stats(
            [b - a for a, b in zip(raw, protected, strict=True)]
        ),
    }


def run(*, timing: bool = True) -> dict[str, object]:
    admin, subject, partner, receiver, scanner = (token_urlsafe(32) for _ in range(5))
    secrets = [admin, subject, partner, scanner, receiver]
    with (
        workspace(admin, subject, receiver, partner_token=partner) as app,
        loopback_server(app) as port,
        private_service(scanner) as raw_port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}", timeout=12, trust_env=False
        ) as client,
        httpx.Client(
            base_url=f"http://127.0.0.1:{raw_port}", timeout=5, trust_env=False
        ) as raw,
    ):
        app.state.port = port

        def login(token: str, path: str = "auth/login") -> dict[str, str]:
            reply = client.post(
                "/api/" + path, json={"token": token}
            ).raise_for_status()
            session = str(reply.json()["access_token"])
            secrets.append(session)
            return {"Authorization": "Bearer " + session}

        operator, user, recipient = login(admin), login(subject), login(partner)
        auditor = login(receiver, "receiver/login")

        def post(path: str, body: object, headers: dict[str, str] = operator) -> Any:
            return (
                client.post("/api/" + path, json=body, headers=headers)
                .raise_for_status()
                .json()
            )

        def read(path: str, headers: dict[str, str] = operator) -> Any:
            result = client.get("/api/" + path, headers=headers).raise_for_status()
            require(
                not any(
                    json.dumps(value) in result.text for value in (*MARKERS, *secrets)
                ),
                "Sensitive value in evidence",
            )
            return result.json()

        def action(name: str) -> Any:
            post("demo/actions", {"action": name})
            return read("demo/state")

        def gateway(path: str = PATH) -> httpx.Response:
            return client.get("/gateway" + path, headers=recipient)

        def denial(reason: str, path: str = PATH) -> None:
            result = gateway(path)
            require(
                result.status_code == 403
                and result.json()["code"] == reason
                and "X-Transfer-Envelope" not in result.headers,
                "Incorrect denial",
            )

        def direct() -> None:
            result = raw.get(PATH, headers={"Authorization": "Bearer " + scanner})
            require(
                result.status_code == 200 and len(result.json()) == 5, "Direct response"
            )

        def protected() -> None:
            result = gateway()
            require(
                result.status_code == 200
                and set(result.json()) == {"name", "loan_status"}
                and "X-Transfer-Envelope" in result.headers,
                "Gateway projection",
            )

        require(raw.get(PATH, headers=recipient).status_code == 403, "Raw access")
        require(client.get(PATH, headers=recipient).status_code == 404, "Raw route")
        require(
            client.get("/api/receiver/events", headers=operator).status_code == 401
            and client.get("/api/demo/state", headers=auditor).status_code == 401,
            "Role separation",
        )
        denial("CONSENT_MISSING")
        baseline = action("baseline")
        require(len(baseline["findings"]) == 3, "Baseline")
        grant = post(
            "subject/consents",
            {
                "partner_id": "partner-01",
                "purpose": "loan_processing",
                "notice_version": "1",
                "scope": [["name"], ["loan_status"]],
                "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            },
            user,
        )
        denial("POLICY_UNAVAILABLE")
        post("policies/loan-v1/publish", {"expected_version": 1})
        denial("PURPOSE_NOT_PERMITTED", PATH + "?purpose=marketing")
        denial("SUBJECT_NOT_AUTHORIZED", "/loans/subject-03")
        if timing:
            latency = benchmark(direct, protected)
        else:
            direct()
            protected()
            latency = None
        proof = action("rescan")["proof"]
        require(proof["status"] == "clean" and proof["audit_verified"], "Matched proof")

        def manifest(version: int, fields: list[str]) -> None:
            body = {
                "fields": [
                    {"path": [name], "type": "string", "required": True}
                    for name in fields
                ]
            }
            post("receiver/manifests/validate", body, auditor)
            post(
                "receiver/manifests",
                {"manifest": body, "expected_version": version - 1},
                auditor,
            )
            post("receiver/manifests/publish", {"expected_version": version}, auditor)

        manifest(1, ["name", "loan_status"])
        accepted = action("deliver")["transfer"]
        require(
            accepted["receiver_status"] == "accepted"
            and accepted["fields"] == ["loan_status", "name"],
            "Acceptance",
        )
        manifest(2, ["name"])
        held = action("deliver")["transfer"]
        require(
            held["receiver_status"] == "quarantined" and held["fields"] == ["name"],
            "Quarantine",
        )
        invalid = action("invalid")["transfer"]
        require(
            invalid["receiver_reason"] == "ENVELOPE_INVALID" and not invalid["fields"],
            "Envelope",
        )
        replay = action("replay")["transfer"]
        require(replay["replay_reason"] == "REPLAY_DETECTED", "Replay")
        incoming = read("receiver/events", auditor)["items"]
        require(len(incoming) == 5, "Receiver count")
        withheld = [
            f for e in incoming for f in e["event"]["fields"] if f["action"] == "strip"
        ]
        require(
            len(withheld) == 2 and all(f["path"] == ["loan_status"] for f in withheld),
            "Receiver paths",
        )
        draft = {
            k: v
            for k, v in baseline["policy"].items()
            if k not in ("id", "status", "version")
        }
        draft["fields"] = [
            {"path": ["name"], "action": "allow"},
            {"path": ["loan_status"], "action": "mask"},
        ]
        policy = post("policies", draft)
        post("policies/" + policy["id"] + "/publish", {"expected_version": 2})
        masked = gateway().raise_for_status().json()
        require(
            set(masked) == {"name", "loan_status"}
            and masked["loan_status"] == "[masked]",
            "Mask",
        )
        post("subject/consents/" + grant["id"] + "/revoke", {}, user)
        for _ in range(5):
            denial("CONSENT_REVOKED")
        failed = action("rescan")["proof"]
        require(
            failed["status"] == "inconclusive" and not failed["resolved"],
            "Denied proof",
        )
        chain = read("audit/verify")
        other = read("receiver/audit/verify", auditor)
        require(chain["chain_id"] != other["chain_id"], "Independent journals")
        events = read("audit/events?limit=100")["items"]
        require(len(events) == chain["sequence"], "Sender count")
        allowed = [e for e in events if e["event"]["outcome"] == "allow"]
        reasons = Counter(e["event"]["reason"] for e in events)
        actions = Counter(f["action"] for e in allowed for f in e["event"]["fields"])
        require(
            actions["mask"] == 1 and reasons["CONSENT_REVOKED"] == 6, "Decision counts"
        )
        strips = [
            f for e in allowed for f in e["event"]["fields"] if f["action"] == "strip"
        ]
        require(len(strips) == 3 * len(allowed), "Sender strips")
        require(
            all(f["path"][0] in ("phone", "pan", "internal_notes") for f in strips),
            "Strip scope",
        )
        for receipt in incoming:
            if receipt["context"]["receipt"]["verified"]:
                require(
                    any(
                        e["event"]["transfer_id"] == receipt["event"]["transfer_id"]
                        for e in allowed
                    ),
                    "Transfer correlation",
                )
        return {
            "latency": latency,
            "enforcement": {
                "permitted": len(allowed),
                "denied": len(events) - len(allowed),
                "field_actions": dict(actions),
                "reasons": dict(reasons),
                "stripped_paths": len(strips),
                "post_revoke_denials": reasons["CONSENT_REVOKED"],
            },
            "closure": {
                "baseline": len(baseline["findings"]),
                "resolved": len(proof["resolved"]),
                "persists": len(proof["persists"]),
                "new": len(proof["new"]),
                "inconclusive": 1,
            },
            "receiver": {
                **Counter(e["context"]["receipt"]["status"] for e in incoming),
                "withheld_paths": len(withheld),
            },
            "verified_entries": {
                "sender": chain["sequence"],
                "receiver": other["sequence"],
            },
        }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "fixture_revision": "1.0.0",
                "fixture_sha256": sha256(
                    (DEMO / "fixtures/loans.json").read_bytes()
                ).hexdigest(),
                "python": platform.python_version(),
                "os": platform.platform(),
                "discovery": discovery(),
                "classifier": evaluate("release.json"),
                **run(),
            },
            indent=2,
            sort_keys=True,
        )
    )
