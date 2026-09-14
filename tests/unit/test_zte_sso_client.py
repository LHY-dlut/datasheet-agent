import httpx

from datasheet_agent.adapters.zte_sso import LocalUDSSSOClient


async def test_local_uds_sso_parses_wrapped_response_without_logging_credentials() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["referer"] == "http://127.0.0.1"
        assert request.url.params["appId"] == "1000000000"
        return httpx.Response(
            200,
            text='({"ZTEDPGSSOUser":"000001","ZTEDPGSSOCookie":"secret"})',
        )

    client = LocalUDSSSOClient(
        httpx.URL("https://127.0.0.1:19996/requestToken?appId=1000000000"),
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    credentials = await client.get_credentials()
    await client.close()

    assert credentials.employee_number == "000001"
    assert credentials.token == "secret"
