import asyncio
from unittest.mock import AsyncMock, MagicMock, call

from src.fetch_checklists import CHECKLIST_API, fetch_checklists_async


def test_checklist_api_returns_available_details_when_another_checklist_fails(monkeypatch):
    data = {"durationHrs": 0.5, "obs": [{"obsId": "O1", "mediaCounts": {"P": 1}}]}
    available = MagicMock(status=200, json=AsyncMock(return_value=data))
    unavailable = MagicMock(status=404)
    session = MagicMock()
    requests = {}
    for sub_id, response in [("S1", available), ("S2", unavailable)]:
        request = MagicMock()
        request.__aenter__.return_value = response
        requests[f"{CHECKLIST_API}/{sub_id}"] = request
    session.get.side_effect = lambda url, **kwargs: requests[url]
    client = MagicMock()
    client.return_value.__aenter__.return_value = session
    monkeypatch.setattr("src.fetch_checklists.aiohttp.ClientSession", client)

    assert asyncio.run(fetch_checklists_async(["S1", "S2"], "test-token")) == {"S1": data}
    assert client.call_args.kwargs["headers"] == {"X-eBirdApiToken": "test-token"}
    session.get.assert_has_calls([
        call(f"{CHECKLIST_API}/S1", allow_redirects=False),
        call(f"{CHECKLIST_API}/S2", allow_redirects=False),
    ], any_order=True)
