"""Ad-hoc ElevenLabs webhook diagnostics. Safe to delete after use."""
import asyncio
import json
from urllib.parse import urlparse

import httpx

from backend.libs.db.connection import close_database_connection, get_db_connection
from backend.libs.security.field_crypto import decrypt_secret


async def main() -> None:
    async with get_db_connection(autocommit=True) as conn:
        async with conn.cursor() as cur:
            await cur.execute(
                """
                SELECT t.name, w.tenant_id, w.is_active,
                       w.webhook_secret_enc IS NOT NULL AS has_secret,
                       w.webhook_token,
                       w.api_key_enc
                FROM elevenlabs_workspaces w
                JOIN tenants t ON t.id = w.tenant_id
                ORDER BY t.name
                """
            )
            rows = await cur.fetchall()
            print("== workspaces ==")
            for row in rows:
                print(
                    "name=%s tenant=%s is_active=%s has_secret=%s token=%s"
                    % (
                        row["name"],
                        row["tenant_id"],
                        row["is_active"],
                        row["has_secret"],
                        row["webhook_token"],
                    )
                )

            await cur.execute(
                """
                SELECT received_at, tenant_id, event_type, external_event_id,
                       status, attempts, error_message
                FROM webhook_events
                ORDER BY received_at DESC
                LIMIT 20
                """
            )
            events = await cur.fetchall()
            print("\n== last 20 webhook_events ==")
            for row in events:
                print(dict(row))
            if not events:
                print("(none)")

            await cur.execute(
                """
                SELECT created_at, tenant_id, channel, external_conversation_id,
                       message_count, audio_status
                FROM conversations
                ORDER BY created_at DESC
                LIMIT 10
                """
            )
            convos = await cur.fetchall()
            print("\n== last 10 conversations ==")
            for row in convos:
                print(dict(row))
            if not convos:
                print("(none)")

            await cur.execute(
                """
                SELECT tenant_id, channel, agent_id, phone_number_id, label, is_active
                FROM elevenlabs_channels
                ORDER BY created_at DESC
                """
            )
            channels = [dict(r) for r in await cur.fetchall()]
            print("\n== channels ==")
            for row in channels:
                print(row)
            if not channels:
                print("(none)")

    for row in rows:
        api_key_enc = row["api_key_enc"]
        if not api_key_enc:
            continue
        try:
            api_key = decrypt_secret(api_key_enc)
        except Exception as exc:  # noqa: BLE001
            print(
                "\n!! could not decrypt api key for tenant %s: %s"
                % (row["tenant_id"], exc)
            )
            continue
        print(
            "\n== ElevenLabs workspace webhooks for tenant %s =="
            % row["tenant_id"]
        )
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.get(
                    "https://api.elevenlabs.io/v1/workspace/webhooks",
                    params={"include_usages": "true"},
                    headers={"xi-api-key": api_key, "Accept": "application/json"},
                )
            print("HTTP", resp.status_code)
            if resp.status_code != 200:
                print(resp.text[:500])
                continue
            data = resp.json()
            for wh in data.get("webhooks", []):
                url = wh.get("webhook_url") or ""
                path = urlparse(url).path
                token_in_url = path.rsplit("/", 1)[-1] if path else ""
                print(
                    json.dumps(
                        {
                            "name": wh.get("name"),
                            "webhook_id": wh.get("webhook_id"),
                            "created_at_unix": wh.get("created_at_unix"),
                            "webhook_url": url,
                            "url_token_matches_db": token_in_url
                            == row["webhook_token"],
                            "auth_type": wh.get("auth_type"),
                            "is_disabled": wh.get("is_disabled"),
                            "is_auto_disabled": wh.get("is_auto_disabled"),
                            "usage": wh.get("usage"),
                            "events": wh.get("events"),
                            "most_recent_failure_error_code": wh.get(
                                "most_recent_failure_error_code"
                            ),
                            "most_recent_failure_timestamp": wh.get(
                                "most_recent_failure_timestamp"
                            ),
                        },
                        default=str,
                    )
                )
        except Exception as exc:  # noqa: BLE001
            print("!! request failed:", exc)
            continue

        agent_ids = sorted(
            {
                c["agent_id"]
                for c in channels
                if str(c["tenant_id"]) == str(row["tenant_id"]) and c.get("agent_id")
            }
        )
        if not agent_ids:
            print("no channel agent_id mapped for tenant", row["tenant_id"])
        try:
            from datetime import datetime, timezone

            async with httpx.AsyncClient(timeout=30.0) as client:
                if not agent_ids:
                    la = await client.get(
                        "https://api.elevenlabs.io/v1/convai/agents",
                        params={"page_size": 20},
                        headers={"xi-api-key": api_key, "Accept": "application/json"},
                    )
                    print("agents list HTTP", la.status_code)
                    if la.status_code == 200:
                        for ag in (la.json().get("agents") or [])[:5]:
                            print(
                                "  agent_id=%s name=%s"
                                % (ag.get("agent_id"), ag.get("name"))
                            )
                            agent_ids.append(ag.get("agent_id"))
                    else:
                        print(la.text[:300])
                for agent_id in agent_ids:
                    a = await client.get(
                        "https://api.elevenlabs.io/v1/convai/agents/%s" % agent_id,
                        headers={"xi-api-key": api_key, "Accept": "application/json"},
                    )
                    print("\n-- agent %s GET HTTP %s" % (agent_id, a.status_code))
                    if a.status_code == 200:
                        ad = a.json()
                        ps = ad.get("platform_settings") or {}
                        wh_override = (
                            (ps.get("workspace_overrides") or {}).get("webhooks")
                        )
                        print(
                            "name=%s version_id=%s webhooks_override=%s"
                            % (
                                ad.get("name"),
                                ad.get("version_id"),
                                json.dumps(wh_override, default=str),
                            )
                        )
                        current_version_id = ad.get("version_id")
                    else:
                        print(a.text[:300])

                    c2 = await client.get(
                        "https://api.elevenlabs.io/v1/convai/conversations",
                        params={"agent_id": agent_id, "page_size": 8},
                        headers={"xi-api-key": api_key, "Accept": "application/json"},
                    )
                    print("-- conversations GET HTTP %s" % c2.status_code)
                    seen_versions = set()
                    if current_version_id:
                        seen_versions.add(current_version_id)
                    if c2.status_code != 200:
                        print(c2.text[:300])
                        continue
                    for conv in c2.json().get("conversations", []):
                        if conv.get("version_id"):
                            seen_versions.add(conv["version_id"])
                        st = conv.get("start_time_unix_secs")
                        dur = int(conv.get("call_duration_secs") or 0)
                        start_utc = (
                            datetime.fromtimestamp(st, tz=timezone.utc).isoformat()
                            if st
                            else None
                        )
                        end_utc = (
                            datetime.fromtimestamp(st + dur, tz=timezone.utc).isoformat()
                            if st
                            else None
                        )
                        print(
                            json.dumps(
                                {
                                    "conversation_id": conv.get("conversation_id"),
                                    "status": conv.get("status"),
                                    "start_utc": start_utc,
                                    "end_utc": end_utc,
                                    "duration_s": dur,
                                    "message_count": conv.get("message_count"),
                                    "version_id": conv.get("version_id"),
                                    "branch_id": conv.get("branch_id"),
                                    "initiation_source": conv.get(
                                        "conversation_initiation_source"
                                    ),
                                },
                                default=str,
                            )
                        )
                    for vid in sorted(seen_versions):
                        vm = await client.get(
                            "https://api.elevenlabs.io/v1/convai/agents/%s/versions/%s"
                            % (agent_id, vid),
                            headers={"xi-api-key": api_key, "Accept": "application/json"},
                        )
                        if vm.status_code == 200:
                            md = vm.json()
                            ts = md.get("time_committed_secs")
                            print(
                                "version %s seq=%s committed_utc=%s"
                                % (
                                    vid,
                                    md.get("seq_no_in_branch"),
                                    datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
                                    if ts
                                    else None,
                                )
                            )
                        else:
                            print("version %s metadata HTTP %s" % (vid, vm.status_code))
        except Exception as exc:  # noqa: BLE001
            print("!! agent/conversation request failed:", exc)


async def _run() -> None:
    try:
        await main()
    finally:
        await close_database_connection()


if __name__ == "__main__":
    asyncio.run(_run())
