import os
import random
import json
import copy

import discord

from rpgbotcompanion import calculate_companion_full_stats, calculate_damage_reduction, companion_attack
from rpgbotequipment import EQUIPMENT_LIBRARY, calculate_attributes, calculate_boss_attributes_full, format_equipment, get_random_loot_for_boss

SKILL_FILE = "skills.json"
if os.path.exists(SKILL_FILE):
    with open(SKILL_FILE, "r", encoding="utf-8") as f:
        skills_data = json.load(f)
else:
    skills_data = {}


def random_stat_distribution(total_points, stats=["str", "dex", "int", "vit"]):
    # Chia ngẫu nhiên thành len(stats) phần, mỗi phần ≥ 0
    splits = sorted(random.sample(range(1, total_points), len(stats) - 1))
    values = [a - b for a, b in zip(splits + [total_points], [0] + splits)]
    random.shuffle(values)
    return dict(zip(stats, values))

def create_battle_tower_boss(floor_number):
    if floor_number >= 50:
        with open("ultimate_bosses.json", "r", encoding="utf-8") as f:
            boss_catalog = json.load(f)
    else:
        with open("bosses.json", "r", encoding="utf-8") as f:
            boss_catalog = json.load(f)

    template = copy.deepcopy(random.choice(boss_catalog))
    total_stat_points = floor_number * 30
    stat_distribution = random_stat_distribution(total_stat_points)

    xp = min(int(300 + floor_number * 2300),50000)
    gold = int(300 + floor_number * 3100)
    if floor_number > 80: gold = 0
    scaled_boss = {
        "name": f"{template['name']} (Tầng {floor_number})",
        "xp": xp,
        "gold": gold,
        "atk_type": template.get("atk_type", "physical"),
        "battle_tower": True,
        "floor": floor_number,
        "buffs": template.get("buffs", []),
        "debuffs": template.get("debuffs", []),
        **stat_distribution
    }

    # Tính thuộc tính đầy đủ
    full_stats = calculate_boss_attributes_full(scaled_boss)
    scaled_boss.update(full_stats)

    # Thêm các trường cần thiết cho xử lý chiến đấu
    scaled_boss["current_hp"] = scaled_boss["max_hp"]
    scaled_boss["hit_by"] = {}
    scaled_boss["hp_by"] = {}
    scaled_boss["last_hit_by"] = None
    scaled_boss["active_buffs"] = []
    scaled_boss["magic_barrier"] = 0  # nếu có shield phép trong game
    scaled_boss["gem"] = 2 + (floor_number // 10) * 2

    return scaled_boss


with open("players.json", "r", encoding="utf-8") as f:
    players = json.load(f)

def get_challenge_leaderboard(players: dict, top_n=10):
    leaderboard = [
        {"uid": uid, "name": p["name"], "level": p.get("highest_challenge_level", 0)}
        for uid, p in players.items()
        if p.get("highest_challenge_level", 0) > 0
    ]
    leaderboard.sort(key=lambda x: x["level"], reverse=True)
    return leaderboard[:top_n], leaderboard
