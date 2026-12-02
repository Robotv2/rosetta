from rosetta.naming import UniqueIds


def test_slot_ids_are_unique_identifiers() -> None:
    ids = UniqueIds()

    assert [ids.new(name) for name in ["KPI 1", "KPI 1", "Comment", "1st chart", "--"]] == [
        "kpi_1",
        "kpi_1_2",
        "comment",
        "block_1st_chart",
        "block",
    ]
