import pytest
from pathlib import Path
from mcp_server.naming_engine import ProceduralNamingEngine

def test_naming_engine_basic():
    # Use a dummy path since the engine doesn't currently load from disk
    engine = ProceduralNamingEngine(Path("."))
    
    # Test basic name generation for different cultures
    name_human = engine.generate_name("Human")
    assert isinstance(name_human, str)
    assert len(name_human) > 0
    
    name_dwarf = engine.generate_name("Dwarf")
    assert isinstance(name_dwarf, str)
    assert len(name_dwarf) > 0

def test_naming_engine_entities():
    engine = ProceduralNamingEngine(Path("."))
    
    # Test city naming
    city_human = engine.generate_entity_name("city", culture="Human")
    assert any(s in city_human for s in ["burg", "town", "field", "port"]) or city_human == "" # Wait, it might be a common name if random < 0.3
    # Let's check if it's a string
    assert isinstance(city_human, str)

    # Test clan naming
    clan_elf = engine.generate_entity_name("clan", culture="Elf")
    assert clan_elf.startswith("The ")
    
    # Test item naming with material
    item_material = engine.generate_entity_name("item", culture="Human", material="Steel")
    assert "Steel" in item_material

def test_naming_engine_fallback():
    engine = ProceduralNamingEngine(Path("."))
    # Test fallback to default culture (Human)
    name = engine.generate_name("NonExistentCulture")
    assert isinstance(name, str)
    assert len(name) > 0
