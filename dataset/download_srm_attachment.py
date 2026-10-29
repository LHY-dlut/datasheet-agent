"""Download the original SRM attachment for a component code into traj_pdf.

Usage: python download_srm_attachment.py <component_code> <file_name>
"""

import asyncio
import sys
from pathlib import Path

from pydantic import HttpUrl

from datasheet_agent.adapters.srm import SRMAuth, SRMClient
from datasheet_agent.adapters.zte_sso import credentials_from_environment

OUTPUT_DIR = Path(__file__).parent / "traj_pdf"


async def main(component_code: str, file_name: str) -> None:
    creds = credentials_from_environment()
    if creds is None:
        sys.exit("missing coclaw_empno/coclaw_token credentials")

    client = SRMClient(
        HttpUrl(
            "http://internal-portal.internal/zte-iscp-unproductive-bff/"
            "zte-scm-iscp-bff-service/external/item/split"
        ),
        HttpUrl(
            "https://internal-portal.internal/zte-iscp-unproductive-bff/"
            "zte-scm-iscp-bff-service".replace(
                "zte-scm-iscp-bff-service",
                "zte-iscp-procurementcenter-baseconfig/signature/generate",
            )
        ),
        tenant_id="ifckxwyk",
        timeout_seconds=60,
    )
    auth = SRMAuth(
        employee_number=creds.employee_number, token=creds.token, app_code=creds.app_code
    )
    try:
        attachments = await client.query_documents([component_code], auth)
        matches = [a for a in attachments if a.file_name == file_name]
        if not matches:
            sys.exit(
                f"file {file_name!r} not found; available: "
                + ", ".join(a.file_name for a in attachments)
            )
        download = await client.download(matches[0], auth, max_bytes=104857600)
    finally:
        await client.close()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUTPUT_DIR / file_name
    target.write_bytes(download.body)
    print(f"saved {target} ({len(download.body)} bytes, {download.content_type})")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2]))
