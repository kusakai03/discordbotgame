import json
import random

# Load dữ liệu item từ file gốc
with open("equipments.json", "r", encoding="utf-8") as f:
    items = json.load(f)

LOCKED_STAT_POOL = {
    "weapon_physical": ["phys_atk", "phys_pen", "attack_count", "accuracy", "lifesteal_percent", "counter", "str", "dex", "vit"],
    "weapon_magic": ["magic_atk", "magic_pen", "mana_regen", "manasteal_percent", "accuracy", "attack_count", "int", "sen"],
    "helmet": ["phys_def", "magic_def", "hp_regen", "mana_regen", "magic_barrier", "stamina_regen", "evasion", "counter_resist", "vit", "sen"],
    "armor": ["phys_def", "magic_def", "max_hp", "hp_regen", "counter", "evasion", "aggro", "stamina", "vit", "sen"],
    "glove": ["accuracy", "attack_count", "phys_pen", "stamina_regen", "speed", "dex",  "str", "int"],
    "boots": ["speed", "evasion", "stamina", "stamina_regen", "counter_resist", "dex"]
}

def get_valid_stats(item):
    slot = item.get("slot")
    if not slot or slot not in ["weapon", "helmet", "armor", "glove", "boots"]:
        return []

    if slot == "weapon":
        attack_type = item.get("attack_type", "physical")
        if attack_type == "magic":
            return LOCKED_STAT_POOL["weapon_magic"]
        else:
            return LOCKED_STAT_POOL["weapon_physical"]
    return LOCKED_STAT_POOL[slot]

def fix_locked_stats(item, desired_count=(2, 3)):
    valid_stats = get_valid_stats(item)
    if not valid_stats:
        return item.get("locked_stats", [])

    current_stats = item.get("locked_stats", [])
    filtered = [s for s in current_stats if s in valid_stats]

    # Bổ sung thêm stat nếu chưa đủ
    while len(filtered) < desired_count[0]:
        new_stat = random.choice(valid_stats)
        if new_stat not in filtered:
            filtered.append(new_stat)

    # Giới hạn không quá desired_count[1]
    return filtered[:desired_count[1]]

modified = 0

for item_id, item in items.items():
    if "locked_stats" in item:
        original = item["locked_stats"]
        fixed = fix_locked_stats(item)
        if original != fixed:
            item["locked_stats"] = fixed
            modified += 1
            print(f"{item_id}: {original} → {fixed}")

# Ghi kết quả ra file mới
with open("equipments_update.json", "w", encoding="utf-8") as f:
    json.dump(items, f, indent=2, ensure_ascii=False)

print(f"\nĐã cập nhật {modified} item với locked_stats hợp lý.")
