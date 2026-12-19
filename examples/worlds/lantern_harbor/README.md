# Lantern Harbor: an example world

An original, small world for Whimsy's RPG campaigns. Tests use it, and it shows the seed pack layout:
`world.json`, `personas/`, `characters/`, `lore/` and `scenarios/`. See `services/world_io.py` for the formats.

    python3 manage.py import-world examples/worlds/lantern_harbor --user ADMIN

The lore notes show each visibility:
- public: the sea wall, the fog
- restricted: the ferry fare
- narrator only: Mara's debt
- undiscovered until found: the forty-first lantern

Mara's secret is her own (`secret_ids`); Wren's is hers, for the narrator only.
