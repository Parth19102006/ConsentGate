"""Run the six saved baseline cases on the isolated synthetic service."""

import asyncio

from backend.app.scanner.service import scan
from demo.identities import Identities
from demo.lending_api import DEMO
from demo.runner import demo_database, private_service


def run() -> None:
    identities = Identities()
    with private_service(identities.scanner) as port:
        origin = f"http://127.0.0.1:{port}"
        with demo_database(identities, origin) as db:
            results = asyncio.run(
                scan(
                    db,
                    origin=origin,
                    scanner_token=identities.scanner,
                    cases=(DEMO / "cases/loans.json").read_bytes(),
                    spec=(DEMO / "openapi/lending.json").read_bytes(),
                )
            )
    for result in results:
        print(result.case_id, result.status, result.finding_count, result.reason or "-")


if __name__ == "__main__":
    run()
