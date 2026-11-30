from src.alert_processing import consolidate_alerts, load_rarity_data


def test_rarity_csv_groups_observations_in_rarity_order(tmp_path, monkeypatch):
    path = tmp_path / "species_rarity.csv"
    path.write_text('species,frequency\n"Common, Myna",0.8\nUnknown,\nMissing,NaN\nZero,0\n')
    rarity = load_rarity_data(path)
    assert rarity == {"Common, Myna": 0.8, "Zero": 0.0}
    monkeypatch.setattr("src.alert_processing.SPECIES_RARITY", rarity)

    common = {"comName": "Common, Myna", "speciesCode": "myna", "locName": "Park", "subId": "S1"}
    rare = {**common, "comName": "Rarity", "speciesCode": "rare", "userDisplayName": "Alice"}
    species = consolidate_alerts([
        common, rare, {**rare, "subId": "S2"}, {**rare, "subId": "S3", "locName": "Lake"},
    ])
    assert [alert["comName"] for alert in species] == ["Rarity", "Common, Myna"]
    assert species[0]["locations"] == ["Park", "Lake"]
    assert [obs["subId"] for obs in species[0]["observations"]] == ["S1", "S2", "S3"]
    assert species[0]["observations"][0]["userDisplayName"] == "Alice"
    assert species[1]["observations"][0]["userDisplayName"] == "Anonymous"
