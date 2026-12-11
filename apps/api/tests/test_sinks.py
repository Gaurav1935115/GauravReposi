from mos.sinks import MemorySink


def test_payload_is_stored_as_an_object_not_an_encoded_string() -> None:
    sink = MemorySink()
    sink.write(
        brand_slug="matrix",
        source="shopify",
        stream="orders",
        rows=[{"id": "1", "updated_at": "2026-12-11T00:00:00Z", "total_price": "10.0"}],
        sync_run_id="r1",
    )
    row = sink.tables["raw_shopify.orders"][0]
    assert row["payload"] == {"id": "1", "updated_at": "2026-12-11T00:00:00Z", "total_price": "10.0"}
