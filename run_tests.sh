#!/usr/bin/env bash
# Python suite always; headless Godot smoke test when GODOT points at a Godot 4.5+ binary.
set -euo pipefail
cd "$(dirname "$0")"
# Prefer the environment ./setup.sh --dev creates.
PY=python
[ -x .venv/bin/python ] && PY=.venv/bin/python
"$PY" -m pytest -q mcp_server/tests
if [ -n "${GODOT:-}" ]; then
  "$GODOT" --headless --import --path godot_project >/dev/null 2>&1 || true
  timeout 300 "$GODOT" --headless --path godot_project res://tests/smoke_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/checkpoint_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/delta_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/ui_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/input_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/lore_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/files_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/slice_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/director_link_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/director_actions_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/canon_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/agents_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/npc_control_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/feedback_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/movement_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/regions_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/world_interaction_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/time_quests_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/advancement_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/sheets_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/appearance_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/items_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/inventory_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/tuning_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/magic_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/gear_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/combat_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/progression_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/crafting_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/work_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/needs_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/build_test.tscn
  timeout 300 "$GODOT" --headless --path godot_project res://tests/menus_test.tscn
else
  echo "GODOT not set; skipping headless smoke test."
fi

# Tests must never write runtime state into the shipped project.
stray=$(find godot_project/content \( -name '.restore.*' -o -path '*/content/director/*' -o -name ledger.json -o -path '*/canon/state.json' -o -path '*/content/agent_bridge/*' -o -path '*/content/feedback/*' -o -path '*/content/regions/*' -o -path '*/content/appearance/inbox*' -o -path '*/content/appearance/campaigns.json' -o -path '*/content/characters/npcs/*' -o -path '*/content/characters/looks/*' -o -path '*/content/agents/*' \) 2>/dev/null)
if [ -n "$stray" ]; then
  echo "STRAY RUNTIME FILES IN PROJECT:"; echo "$stray"; exit 1
fi
echo "PROJECT CLEAN"
