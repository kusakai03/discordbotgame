import json
import random
import discord


def load_fame_shop():
    with open("fameshop.json", "r", encoding="utf-8") as f:
        return json.load(f)


def load_set_effects():
    try:
        with open("equipment_set.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return {}


with open("players.json", "r", encoding="utf-8") as f:
    players = json.load(f)

with open("items.json", "r", encoding="utf-8") as f:
    ITEMS_DATA = json.load(f)

with open("equipments.json", "r", encoding="utf-8") as f:
    EQUIPMENT_LIBRARY = json.load(f)

with open("passives.json", "r", encoding="utf-8") as f:
    passive_skills = json.load(f)

with open("advancepassives.json", "r", encoding="utf-8") as f:
    advance_passives = json.load(f)

RARITY_COLORS_RGB = {
    "common": 0xAAAAAA,      # Xám
    "uncommon": 0x00FF00,    # Xanh lá
    "rare": 0x007BFF,        # Xanh dương
    "epic": 0xA020F0,        # Tím
    "legendary": 0xFFA500    # Cam
}

DISMANTLE_VALUES = {
    "common": 1000,
    "uncommon": 4000,
    "rare": 9000,
    "epic": 20000,
    "legendary": 50000
}

def dismantle_equipment(player, index):
    inventory = player.get("inventory", [])
    if not (0 <= index < len(inventory)):
        return None, "❗ Vị trí vật phẩm không hợp lệ."

    item = inventory[index]
    if item.get("type") != "equip":
        return None, "❗ Vật phẩm không phải là trang bị."

    rarity = item.get("rarity", "common")
    gold_reward = DISMANTLE_VALUES.get(rarity, 0)
    item_name = item.get("item_id", "trang bị")
    color_name = RARITY_COLORS.get(rarity, rarity.capitalize())

    del inventory[index]
    player["gold"] = player.get("gold", 0) + gold_reward

    return gold_reward, f"🔧 Đã phân giải {item_name} - {color_name} thành 💰 {gold_reward} vàng."


def create_equipment_embed(item):
    name = item.get("item_id", "Trang bị")
    rarity = item.get("rarity", "common")
    power = item.get("power", 1)
    bonus = item.get("bonus", {})
    identified = item.get("identify_count", 0)

    color = RARITY_COLORS_RGB.get(rarity, 0xAAAAAA)

    embed = discord.Embed(
        title=f"{name.capitalize()} +{power}",
        description=f"Độ hiếm: **{rarity.capitalize()}**",
        color=color
    )

    if identified > 0:
        if bonus:
            bonus_text = "\n".join(f"➕ {stat.upper()} +{value}" for stat, value in bonus.items())
        else:
            bonus_text = "Không có chỉ số cộng thêm."
        embed.add_field(name="Chỉ số ẩn", value=bonus_text, inline=False)
    else:
        embed.description += "\n🔒 Chưa giám định. Dùng `/inspect` để giám định."

    return embed

RARITY_COLORS = {
    "common": "Thường",
    "uncommon": "Tinh chế",
    "rare": "Hiếm",
    "epic": "Sử thi",
    "legendary": "Huyền thoại"
}

def load_equipment_catalog():
    import json
    with open("equipments.json", "r", encoding="utf-8") as f:
        return json.load(f)

EQUIPMENT_CATALOG = load_equipment_catalog()

def generate_equipment_from_catalog(item_id):
    info = EQUIPMENT_CATALOG.get(item_id)
    if not info:
        return None

    # Chọn độ hiếm dựa theo tỉ lệ
    rarity_weights = info.get("rarity_weights", {
        "common": 50,
        "uncommon": 25,
        "rare": 19,
        "epic": 5,
        "legendary": 1
    })

    rarity = random.choices(
        list(rarity_weights.keys()),
        weights=list(rarity_weights.values()),
        k=1
    )[0]

    power = {
        "common": 1,
        "uncommon": 2,
        "rare": 3,
        "epic": 4,
        "legendary": 5
    }[rarity]

    # Xác định loại trang bị
    slot = info.get("slot")  # ví dụ: "weapon", "armor", "ring", v.v.

    # Tính độ bền dựa trên loại trang bị và độ hiếm
    durability = 100  # fallback mặc định nếu không xác định được loại
    if slot == "ring":
        durability = power * 50
    elif slot == "armor":
        durability = power * 200
    elif slot in ["boots", "glove"]:
        durability = power * 100
    elif slot in ["weapon", "helmet"]:
        durability = power * 160

    return {
        "type": "equip",
        "item_id": item_id,
        "rarity": rarity,
        "power": power,
        "durability": durability,
        "identified": False,
        "unlocked": True
    }

def generate_equipment(item_id=None):
    if not item_id:
        item_id = random.choice(["sword", "armor", "helmet", "glove", "boots"])

    rarity = random.choices(
        ["common", "uncommon", "rare", "epic", "legendary"],
        weights=[50, 25, 19, 5, 1],
        k=1
    )[0]

    power = {
        "common": 1,
        "uncommon": 2,
        "rare": 3,
        "epic": 4,
        "legendary": 5
    }[rarity]

    # Trước khi giám định, bonus rỗng
    return {
        "type": "equip",
        "item_id": item_id,
        "rarity": rarity,
        "power": power,
        "identify_count": 0,
        "level": 0,
        "unlocked": True,
        "bonus": {}  # <- Rỗng cho đến khi giám định
    }

def format_equipment(item):
    if item.get("type") == "scroll":
        name = item.get("name") or ITEMS_DATA.get(item.get("item_id"), {}).get("name", item.get("item_id", "Cuộn"))
        amount = item.get("amount", 1)
        return f"📜 {name} × {amount}"

    if item.get("type") == "stacked":
        name = item.get("name") or ITEMS_DATA.get(item.get("item_id"), {}).get("name", item.get("item_id", "???"))
        amount = item.get("amount", 1)
        return f"📦 {name} × {amount}"

    if item.get("type") == "equip":
        item_id = item.get("item_id")
        equip_info = EQUIPMENT_CATALOG.get(item_id, {})

        name = equip_info.get("name", item_id)
        slot = equip_info.get("slot", "???")
        rarity = item.get("rarity", "common")
        color = RARITY_COLORS.get(rarity, "Thường")
        level = item.get("level", 0)
        if "durability" not in item:
            item["durability"] = calculate_max_durability(slot, item.get("power", 1))
        lock_icon = " 🔒" if item.get("locked", False) else ""
        star_text = f" ({level}*)" if level > 0 else ""

        if item.get("identify_count", 0) == 0:
            return f"🧪 {name}{star_text}{lock_icon} (Chưa giám định - {color})"


        result = f"🛡️ {name}{star_text}{lock_icon} - {color} +{level}\n📦 Loại: `{slot}`"

        if slot == "weapon":
            weapon_type = equip_info.get("weapon_type", "???")
            result += f" — Vũ khí: `{weapon_type}`"

        bonus = item.get("bonus", {})
        if bonus:
            stat_text = " | ".join(f"{k.upper()} +{v}" for k, v in bonus.items())
            result += f"\n🔸 {stat_text}"

        return result

    if item.get("type") == "consumable":
        return f"🧪 {item.get('name', 'Vật phẩm tiêu hao')}"

    return "❓ Vật phẩm không xác định"

def identify_equipment(player, index, player_stats=None):
    inv = player.get("inventory", [])
    if not (0 <= index < len(inv)):
        return None
    item = inv[index]
    
    if item.get("type") != "equip":
        return None

    # Sinh thuộc tính ẩn dựa theo phẩm chất
    rarity = item.get("rarity", "common")
    rarity_settings = {
        "common": (1, 10),
        "uncommon": (2, 15),
        "rare": (3, 30),
        "epic": (5, 45),
        "legendary": (5, 50)
    }

    num_lines, max_per_line = rarity_settings[rarity]
    appraisal_bonus = player_stats.get("appraisal_bonus", 0) if player_stats else 0
    bonus_percent = appraisal_bonus / 100

    stats_pool = ["str", "dex", "int", "vit", "sen"]
    selected_stats = random.choices(stats_pool, k=num_lines)

    bonus_stats = {}
    for stat in selected_stats:
        min_val = max(1, int(max_per_line * 0.5 * bonus_percent))
        value = random.randint(min_val, max_per_line)
        bonus_stats[stat] = bonus_stats.get(stat, 0) + value

    # Lưu bonus mới và tăng lượt giám định
    item["bonus"] = bonus_stats
    item["identify_count"] = item.get("identify_count", 0) + 1
    return item

def get_random_loot_for_boss(boss, uid=None, player_stats=None, players=None):
    loot = []
    loot_msgs = []  # Danh sách để gộp thông điệp
    drop_bonus = player_stats.get("drop_bonus", 0) / 100 if player_stats else 0

    # Kiểm tra drops của boss
    for drop in boss.get("drops", []):
        final_chance = drop["chance"] * (1 + drop_bonus)
        if random.random() < final_chance:
            item_id = drop["item_id"]
            item_info = EQUIPMENT_LIBRARY.get(item_id) or ITEMS_DATA.get(item_id)
            if not item_info:
                continue  # Bỏ qua nếu item không tồn tại
            if item_info.get("slot"):  # Là trang bị
                equipment = generate_equipment_from_catalog(item_id)
                if equipment:
                    loot.append(equipment)
                    loot_msgs.append(f"{item_info['name']} ({item_info['slot']})")
            else:  # Là vật phẩm thường
                if uid and players:
                    loot_msg = give_item(players, uid, item_id, 1)
                    if loot_msg:
                        loot_msgs.append(loot_msg.replace("🎁 Nhận ", ""))

    # Cuộn giám định
    scroll_chance = 0.2
    if random.random() < scroll_chance and uid and players:
        loot_msg = give_item(players, uid, "appraisal", 1)
        if loot_msg:
            loot_msgs.append(loot_msg.replace("🎁 Nhận ", ""))

    # Tiền đồng (tongbao)
    tongbao_chance = 0.5
    if random.random() < tongbao_chance and uid and players:
        amount = random.randint(1, 5)
        loot_msg = give_item(players, uid, "tongbao", amount)
        if loot_msg:
            loot_msgs.append(loot_msg.replace("🎁 Nhận ", ""))

    # Ấn tử thần (death_seal)
    if "ultimateboss" in boss.get("id", "").lower() and uid and players and players[uid].get("level", 0) >= 90:
        if random.random() < 0.3:
            amount = random.randint(1, 2)
            loot_msg = give_item(players, uid, "death_seal", amount)
            if loot_msg:
                loot_msgs.append(loot_msg.replace("🎁 Nhận ", ""))

    # Tạo thông điệp gộp
    loot_msg = ", ".join(loot_msgs) if loot_msgs else "Không có vật phẩm"
    return loot, loot_msg

def give_equipment(players, uid, equipment_data):
    if uid not in players:
        return "❗ Người chơi không tồn tại."

    if equipment_data.get("item_id") not in EQUIPMENT_LIBRARY:
        return f"❗ Trang bị '{equipment_data.get('item_id')}' không tồn tại trong thư viện."

    # Thêm durability nếu chưa có
    if "durability" not in equipment_data:
        slot = equipment_data.get("slot")
        power = equipment_data.get("power", 1)

        equipment_data["durability"] = calculate_max_durability(slot, power)

    players[uid].setdefault("inventory", []).append(equipment_data)
    return f"🎁 Bạn đã nhận được: {equipment_data.get('item_id')} ({equipment_data['rarity']}, +{equipment_data['power']})."

def calculate_max_durability(slot: str, power: int) -> int:
    """Tính độ bền tối đa dựa theo loại trang bị và sức mạnh."""
    durability_multiplier = {
        "ring": 50,
        "ring1": 50, "ring2": 50, "ring3": 50, "ring4": 50,
        "glove": 100,
        "boots": 100,
        "helmet": 160,
        "armor": 200,
        "weapon": 160
    }
    multiplier = durability_multiplier.get(slot, 100)  # fallback nếu slot không hợp lệ
    return power * multiplier

def give_item(players, uid, item_id, amount):
    if uid not in players:
        return "❗ Người chơi không tồn tại."

    player = players[uid]

    # Xử lý gold hoặc gem
    if item_id == "gold":
        player["gold"] = player.get("gold", 0) + amount
        return f"🎁 Nhận {amount} vàng."
    if item_id == "gem":
        player["gem"] = player.get("gem", 0) + amount
        return f"🎁 Nhận {amount} đá quý."

    # Tìm dữ liệu vật phẩm
    fame_shop = load_fame_shop()
    item_data = ITEMS_DATA.get(item_id) or fame_shop.get(item_id)
    if not item_data:
        return f"❗ Vật phẩm {item_id} không tồn tại."

    inv = player.setdefault("inventory", [])
    for item in inv:
        if item.get("item_id") == item_id and item.get("type") == item_data["type"]:
            item["amount"] = item.get("amount", 0) + amount
            return f"🎁 Nhận {amount}x {item_data['name']}."

    new_item = {
        "item_id": item_id,
        "name": item_data["name"],
        "type": item_data["type"],
        "amount": amount
    }
    inv.append(new_item)
    return f"🎁 Nhận {amount}x {item_data['name']}."

def apply_equipment_stats(base_attr, equipped_items, equipment_library, player_class=None):
    total_bonus = {"str": 0, "dex": 0, "int": 0, "vit": 0, "lck": 0, "sen": 0}
    ring_stat_boosts = {}  # Boost các stat phụ như crit_rate, evasion, counter...

    valid_slots = ["weapon", "helmet", "armor", "glove", "boots", "ring1", "ring2", "ring3", "ring4"]

    WEAPON_SCALE_TABLE = {
        "sword": {
            "warrior": 1.2, "mage": 0.8, "rogue": 1.0, "paladin": 1.0,
            "pathfinder": 1.1, "oracle": 0.8, "archer": 0.8,
            "wuxia": 1.3, "xianxia": 1.4, "jiangwu": 1.2,
            "dancer": 1.2, "hunter": 0.9, "cleric": 1.0
        },
        "greatsword": {
            "warrior": 1.5, "mage": 0.6, "rogue": 0.9, "paladin": 1.2,
            "pathfinder": 1.0, "oracle": 0.7, "archer": 0.6,
            "wuxia": 1.2, "xianxia": 0.7, "jiangwu": 1.2,
            "dancer": 0.7, "hunter": 0.8, "cleric": 0.4
        },
        "axe": {
            "warrior": 1.4, "mage": 0.7, "rogue": 0.8, "paladin": 1.3,
            "pathfinder": 1.1, "oracle": 0.7, "archer": 0.7,
            "wuxia": 1.1, "xianxia": 0.9, "jiangwu": 1.2,
            "dancer": 0.8, "hunter": 0.9, "cleric": 0.6
        },
        "bow": {
            "warrior": 0.9, "mage": 1.1, "rogue": 1.3, "paladin": 0.6,
            "pathfinder": 1.2, "oracle": 0.9, "archer": 1.4,
            "wuxia": 1.1, "xianxia": 1.3, "jiangwu": 1.0,
            "dancer": 1.1, "hunter": 1.3, "cleric": 0.8
        },
        "crossbow": {
            "warrior": 0.8, "mage": 0.6, "rogue": 1.2, "paladin": 0.7,
            "pathfinder": 1.2, "oracle": 0.8, "archer": 1.4,
            "wuxia": 1.0, "xianxia": 1.0, "jiangwu": 1.0,
            "dancer": 1.1, "hunter": 1.3, "cleric": 0.8
        },
        "dagger": {
            "warrior": 0.9, "mage": 0.8, "rogue": 1.4, "paladin": 0.7,
            "pathfinder": 1.2, "oracle": 1.0, "archer": 1.2,
            "wuxia": 1.3, "xianxia": 1.1, "jiangwu": 0.8,
            "dancer": 1.4, "hunter": 1.0, "cleric": 0.6
        },
        "spear": {
            "warrior": 1.3, "mage": 0.6, "rogue": 1.1, "paladin": 1.2,
            "pathfinder": 1.2, "oracle": 1.0, "archer": 1.0,
            "wuxia": 1.3, "xianxia": 1.1, "jiangwu": 1.4,
            "dancer": 1.0, "hunter": 1.0, "cleric": 0.7
        },
        "staff": {
            "warrior": 0.6, "mage": 1.6, "rogue": 0.7, "paladin": 0.8,
            "pathfinder": 0.9, "oracle": 1.3, "archer": 0.9,
            "wuxia": 0.8, "xianxia": 1.2, "jiangwu": 0.5,
            "dancer": 0.7, "hunter": 0.9, "cleric": 1.2
        },
        "shield": {
            "warrior": 1.0, "mage": 0.5, "rogue": 0.6, "paladin": 1.5,
            "pathfinder": 0.8, "oracle": 1.1, "archer": 0.7,
            "wuxia": 0.9, "xianxia": 0.8, "jiangwu": 1.1,
            "dancer": 0.7, "hunter": 0.6, "cleric": 1.1
        },
        "book": {
            "warrior": 0.7, "mage": 1.1, "rogue": 0.7, "paladin": 0.7,
            "pathfinder": 0.8, "oracle": 1.2, "archer": 0.9,
            "wuxia": 0.9, "xianxia": 1.2, "jiangwu": 0.6,
            "dancer": 1.0, "hunter": 0.8, "cleric": 1.3
        },
        "blade": {
            "warrior": 1.0, "mage": 0.7, "rogue": 1.2, "paladin": 0.9,
            "pathfinder": 1.1, "oracle": 0.9, "archer": 1.0,
            "wuxia": 1.4, "xianxia": 1.3, "jiangwu": 1.3,
            "dancer": 1.4, "hunter": 1.0, "cleric": 0.5
        },
        "chakram": {
            "warrior": 0.9, "mage": 1.0, "rogue": 1.3, "paladin": 0.7,
            "pathfinder": 1.2, "oracle": 1.0, "archer": 1.2,
            "wuxia": 1.3, "xianxia": 1.2, "jiangwu": 1.0,
            "dancer": 1.5, "hunter": 1.2, "cleric": 1.0
        },
        "revolver": { 
            "warrior": 0.9, "mage": 0.9, "rogue": 1.2, "paladin": 0.8,
            "pathfinder": 1.3, "oracle": 0.8, "archer": 1.3,
            "wuxia": 1.0, "xianxia": 0.9, "jiangwu": 1.0,
            "dancer": 1.1, "hunter": 1.5, "cleric": 0.7
        },
        "pendant": {
            "warrior": 0.5, "mage": 1.1, "rogue": 0.6, "paladin": 0.7,
            "pathfinder": 0.9, "oracle": 1.3, "archer": 0.6,
            "wuxia": 0.7, "xianxia": 1.1, "jiangwu": 0.5,
            "dancer": 0.9, "hunter": 0.8,
            "cleric": 1.5  # 👈 Thêm dòng này
        }
    }
    WEAPON_ATTACK_COUNT = {
        "sword": 2,
        "greatsword": 1,
        "axe": 1,
        "bow": 2,
        "crossbow": 2,
        "dagger": 3,
        "spear": 1,
        "staff": 1,
        "shield": 1,
        "book": 1,
        "blade": 2,
        "chakram": 2,
        "revolver": 1,
        "pendant": 1
    }
    


# Bước 1: Cộng bonus chỉ số cơ bản từ trang bị
    for slot in valid_slots:
        eq = equipped_items.get(slot)
        if not eq or eq.get("type") != "equip":
            continue
        bonus = eq.get("bonus", {})
        level = eq.get("level", 0)
        level_bonus = 1 + min(level, 30) * 0.05
        for stat in total_bonus:
            total_bonus[stat] += bonus.get(stat, 0) * level_bonus

    # 👉 NEW: Cộng base_attr vào total_bonus để các boost phần trăm có hiệu lực
    for stat in total_bonus:
        total_bonus[stat] += base_attr.get(stat, 0)

    # Bước 1.5: Tăng phần trăm stat cơ bản từ nhẫn (str, dex, int, vit, lck, sen)
    for slot in valid_slots:
        eq = equipped_items.get(slot)
        if not eq or eq.get("type") != "equip":
            continue
        item_id = eq.get("item_id")
        equip_info = equipment_library.get(item_id, {})
        if equip_info.get("slot") != "ring":
            continue
        stats_boosted = equip_info.get("stat") or []
        power = eq.get("power", 0)
        level = eq.get("level", 0)
        level_bonus = 1 + min(level, 30) * 0.05
        effective_power = power * level_bonus
        for stat_key in stats_boosted:
            boost = effective_power * 0.05
            if stat_key in total_bonus:
                total_bonus[stat_key] *= (1 + boost)
            elif stat_key in [
                "crit_rate", "crit_dmg", "evasion", "counter", "accuracy",
                "lifesteal_percent", "phys_pen", "magic_pen", "effect_res", "magic_barrier", "effect_pierce"
            ]:
                ring_stat_boosts[stat_key] = ring_stat_boosts.get(stat_key, 0) + boost


    # Bước 2: Tính stat cơ bản sau bonus và boost
    str_val = total_bonus["str"]
    dex_val = total_bonus["dex"]
    int_val = total_bonus["int"]
    vit_val = total_bonus["vit"]
    lck_val = total_bonus["lck"]
    sen_val = total_bonus["sen"]

    stats = {
        "max_hp": 100 + vit_val * 28 + sen_val * 11 + str_val * 7,
        "mana": 50 + int_val * 14 + sen_val * 16,
        "stamina": 50 + str_val * 2.5,
        "weapon_damage": 0,
        "phys_atk": 10 + str_val * 3.5 + dex_val * 2.2,
        "magic_atk": 10 + int_val * 5 + sen_val * 2.5,
        "phys_def": 5 + vit_val * 3,
        "magic_def": int_val + vit_val + sen_val * 3,
        "crit_rate": lck_val * 0.05 + dex_val * 0.01,
        "crit_dmg": 1.5 + dex_val * 0.002,
        "speed": 10 + dex_val * 2,
        "magic_barrier": int_val * 2 + sen_val * 4,
        "counter": 50 + vit_val * 5,
        "counter_resist": 50 + sen_val * 5,
        "gold_bonus": lck_val * 0.05,
        "xp_bonus": lck_val * 0.05,
        "drop_bonus": min(100, lck_val * 0.1),
        "appraisal_bonus": min(100, lck_val * 0.1),
        "accuracy": 100 + (int_val if player_class == "mage" else dex_val * 1.1 if player_class == "archer" else dex_val),
        "evasion": dex_val * 0.5 + sen_val * 0.5,
        "aggro": base_attr.get("aggro", 100),
        "lifesteal_percent": base_attr.get("lifesteal_percent", 0),
        "manasteal_percent": base_attr.get("manasteal_percent", 0),
        "phys_pen": base_attr.get("phys_pen", 0),
        "magic_pen": base_attr.get("magic_pen", 0),
        "effect_res": min(vit_val * 0.02 + int_val * 0.02, 100),
        "mana_regen":0,
        "stamina_regen":0,
        "hp_regen": 0,
        "ammo": 0,
        "effect_pierce": sen_val* 0.2,
        "damage_overtime": sen_val * 50,
        "attack_count_base": 1,
        "attack_count": 1,
        "base_faith": 0
    }

    # Bước 4: Cộng phần trăm boost từ nhẫn vào các stat phụ
    for key, boost in ring_stat_boosts.items():
        if key in stats:
            stats[key] *= (1 + boost)

    # Bước 5: Áp dụng hiệu lực từ vũ khí và trang bị khác
    for slot in valid_slots:
        eq = equipped_items.get(slot)
        if not eq or eq.get("type") != "equip":
            continue
        item_id = eq.get("item_id")
        power = eq.get("power", 0)
        level = eq.get("level", 0)
        equip_info = equipment_library.get(item_id, {})
        equip_slot = equip_info.get("slot", "")
        weapon_type = equip_info.get("weapon_type", "sword")
        attack_type = equip_info.get("attack_type", "physical")
        level_bonus = 1 + min(level, 30) * 0.05
        class_scale = WEAPON_SCALE_TABLE.get(weapon_type, {}).get(player_class, 1.0)
        effective_power = power * level_bonus * class_scale

        if equip_slot == "weapon":
            stats["accuracy"] += effective_power * 60
            stats["attack_count_base"] = WEAPON_ATTACK_COUNT.get(weapon_type, 1)
            stats["attack_count"] = stats["attack_count_base"]

            if attack_type == "magic":
                stats["weapon_damage"] += effective_power * 42
            else:
                stats["weapon_damage"] += effective_power * 34
            if weapon_type == "shield":
                stats["phys_def"] += effective_power * 200
                stats["counter"] += effective_power * 12720
                if player_class == "paladin":
                    stats["base_faith"] = stats["weapon_damage"] * 8
            if weapon_type in ("sword", "greatsword") and player_class == "paladin":
                stats["base_faith"] = stats["weapon_damage"] * 8
            if weapon_type in ("bow", "crossbow"):
                stats["accuracy"] += effective_power * 100
            if weapon_type in ("sword", "blade") and attack_type == "magic" and player_class == "xianxia":
                stats["accuracy"] += effective_power * 100
            if weapon_type == "spear" and player_class == "jiangwu":
                stats["phys_pen"] += effective_power * 200
            if player_class == "dancer" and weapon_type == "chakram":
                stats["evasion"] += 100 * effective_power
            if player_class == "rogue" and weapon_type == "dagger":
                stats["crit_dmg"] += 0.22 * effective_power
            if player_class == "cleric" and weapon_type == "pendant":
                stats["base_faith"] = stats["weapon_damage"] * 8
            if weapon_type == "revolver":
                stats["ammo"] = 6
                stats["phys_pen"] += effective_power * 200
                stats["magic_pen"] += effective_power * 200
        elif equip_slot == "armor":
            stats["max_hp"] += effective_power * 1870
            stats["phys_def"] += effective_power * 200
            stats["magic_def"] += effective_power * 110
        elif equip_slot == "helmet":
            stats["max_hp"] += effective_power * 1420
        elif equip_slot == "glove":
            stats["crit_rate"] += effective_power * 5
        elif equip_slot == "boots":
            stats["speed"] += effective_power * 10
            stats["evasion"] += effective_power * 30

    return stats

LOCKED_STAT_TABLE = {
        "max_hp": 1500,
        "mana": 1000,
        "counter": 800,
        "magic_pen": 150,
        "phys_pen": 150,
        "phys_atk": 200,
        "magic_atk": 200,
        "str": 10,
        "dex": 10,
        "vit": 10,
        "int": 10,
        "lck": 10,
        "sen": 10,
        "phys_def": 200,
        "magic_def":200,
        "attack_count": 1,
        "speed": 10,
        "stamina": 50,
        "accuracy": 100,
        "evasion": 100,
        "counter_resist": 600,
        "lifesteal_percent": 1,
        "manasteal_percent": 1,
        "gold_bonus": 5,
        "xp_bonus": 5,
        "drop_bonus": 5,
        "appraisal_bonus": 10,
        "magic_barrier": 500,
        "mana_regen": 200,
        "hp_regen": 200,
        "stamina_regen": 20,
        "aggro": -30,
        "effect_pierce": 30,
        "faith": 1000
        }

LOCKED_STAT_MULTIPLIER = {
    "common": 1.0,
    "uncommon": 1.5,
    "rare": 2.0,
    "epic": 2.5,
    "legendary": 3.0
}

def calculate_attributes(p):
    # 1. Khởi tạo base từ điểm cộng và passive
    base = {
        "str": p.get("str", 5),
        "dex": p.get("dex", 5),
        "int": p.get("int", 5),
        "vit": p.get("vit", 5),
        "lck": p.get("lck", 5),
        "sen": p.get("sen", 5)
    }

    # 👉 Nếu là hunter, mỗi 10 bounty tăng 1 lck
    if p.get("class") == "hunter":
        bounty = p.get("bounty", 0)
        base["lck"] += bounty // 10

    # 👉 Tăng base stat theo cấp tiềm năng nếu đạt level tối đa
    potential_lv = p.get("potential_level", 0)
    if p.get("level", 1) >= 300 and potential_lv > 0:
        for stat in base:
            base[stat] *= (1 + 0.01 * potential_lv)

    p.setdefault("active_buffs", [])
    passive = p.get("passive_skills", {})

    for skill_id, level in passive.items():
        skill = {**passive_skills, **advance_passives}.get(skill_id)
        if not skill:
            continue
        for stat, val_per_level in skill.get("effects_per_level", {}).items():
            if stat in base:
                base[stat] += calculate_scaled_effect(val_per_level, level)

    # 2. Locked stats từ trang bị chưa mở khóa
    equipped = p.get("equipped_items", {})
    locked_stats_bonus = {}

    for slot, eq in equipped.items():
        if (not eq or eq.get("type") != "equip" or eq.get("unlocked", True)
        or eq.get("durability", 1) <= 0):
            continue
        if "durability" not in eq:
            eq["durability"] = calculate_max_durability(slot, eq.get("power", 1))
        item_id = eq.get("item_id", "")
        info = EQUIPMENT_LIBRARY.get(item_id, {})
        rarity = eq.get("rarity", "common")
        multiplier = LOCKED_STAT_MULTIPLIER.get(rarity, 1.0)

        for stat in info.get("locked_stats", []):
            bonus = LOCKED_STAT_TABLE.get(stat, 0) * multiplier
            if stat in base:
                base[stat] += bonus
            else:
                locked_stats_bonus[stat] = locked_stats_bonus.get(stat, 0) + bonus

    # 3. Tính boost % từ nhẫn
    core_stats = {"str", "dex", "int", "vit", "lck", "sen"}
    total_bonus_from_ring = {k: 0 for k in base}

    for slot in ["ring1", "ring2", "ring3", "ring4"]:
        eq = equipped.get(slot)
        if not eq or eq.get("type") != "equip":
            continue
        if eq.get("durability", 0) <= 0:
            continue
        info = EQUIPMENT_LIBRARY.get(eq.get("item_id", ""), {})
        if info.get("slot") != "ring":
            continue
        stats_boosted = info.get("stat", [])
        power = eq.get("power", 0)
        level = eq.get("level", 0)
        level_bonus = 1 + min(level, 30) * 0.05
        effective_power = power * level_bonus
        boost = effective_power * 0.05

        for stat in stats_boosted:
            if stat in base:
                before = base[stat]
                base[stat] *= (1 + boost)
                added = base[stat] - before
                total_bonus_from_ring[stat] += added

    # 4. Gọi apply_equipment_stats
    player_class = p.get("class")
    # Bỏ qua trang bị có durability = 0
    equipped = {
        slot: eq for slot, eq in equipped.items()
        if eq and eq.get("type") == "equip" and eq.get("durability", 1) > 0
    }

    final = apply_equipment_stats(base.copy(), equipped, EQUIPMENT_LIBRARY, player_class)

    # 5. Các chỉ số cố định
    final["xp_required"] = 100 + (p.get("level", 1) - 1) * 37 * p.get("level", 1)
    final["aggro"] = 100
    final["lifesteal_percent"] = 0
    final["manasteal_percent"] = 0
    final["mana_regen"] = p.get("mana_regen", 0)
    final["stamina_regen"] = p.get("stamina_regen", 0)
    final["faith"] = final.get("base_faith", 0) + p.get("bonus_faith", 0) 
    if p.get("level", 1) >= 300:
        final["potential_xp_required"] = 500 + potential_lv * 300

    weapon_equipped = equipped.get("weapon")
    weapon_type = None
    if weapon_equipped:
        weapon_id = weapon_equipped.get("item_id", "")
        weapon_info = EQUIPMENT_LIBRARY.get(weapon_id, {})
        weapon_type = weapon_info.get("weapon_type", "")

    for skill_id, level in passive.items():
        skill = {**passive_skills, **advance_passives}.get(skill_id)
        if not skill:
            continue
        for stat, val_per_level in skill.get("effects_per_level", {}).items():
            if stat.startswith("weapon_damage_"):
                required_type = stat.split("_")[-1]
                if required_type == weapon_type:
                    final["weapon_damage"] = final.get("weapon_damage", 0) + calculate_scaled_effect(val_per_level, level)
            elif stat not in base:
                final[stat] = final.get(stat, 0) + calculate_scaled_effect(val_per_level, level)

    # 6. Bonus từ set
    set_counts = {}
    for slot, eq in equipped.items():
        if not eq or eq.get("type") != "equip":
            continue
        info = EQUIPMENT_LIBRARY.get(eq.get("item_id", ""), {})
        set_name = info.get("set")
        if set_name:
            set_counts[set_name] = set_counts.get(set_name, 0) + 1

    for set_name, count in set_counts.items():
        if count >= 4:
            set_bonus = load_set_effects().get(set_name, {}).get("bonus", {})
            for stat, value in set_bonus.items():
                final[stat] = final.get(stat, 0) + value

    for slot in ["ring1", "ring2", "ring3", "ring4"]:
        eq = equipped.get(slot)
        if not eq or eq.get("type") != "equip":
            continue
        if eq.get("durability", 0) <= 0:
            continue
        info = EQUIPMENT_LIBRARY.get(eq.get("item_id", ""), {})
        if info.get("slot") != "ring":
            continue
        stats_boosted = info.get("stat", [])
        power = eq.get("power", 0)
        level = eq.get("level", 0)
        level_bonus = 1 + min(level, 30) * 0.05
        effective_power = power * level_bonus
        boost = effective_power * 0.05

        for stat in stats_boosted:
            if stat not in base:
                final[stat] = final.get(stat, 0) * (1 + boost)

    # Áp dụng buff
    final = process_buffs(p, final)

    for stat in total_bonus_from_ring:
        final[stat + "_from_ring"] = total_bonus_from_ring[stat]

    # Cộng locked stat cuối cùng
    for stat, bonus in locked_stats_bonus.items():
        final[stat] = final.get(stat, 0) + bonus

    return final

def calculate_boss_attributes_full(boss):
    # Chỉ số cơ bản
    str_ = boss.get("str", 0)
    dex = boss.get("dex", 0)
    vit = boss.get("vit", 0)
    intg = boss.get("int", 0)

    # Thuộc tính phụ
    max_hp = vit * 376 + str_ * 68
    mana = intg * 10 + 50
    stamina = dex * 3 + 100

    phys_atk = str_ * 9 + dex * 3.5    
    magic_atk = intg * 13
    phys_def = 1000 + vit * 1.8
    magic_def = 1000 + intg * 1.9 + vit * 0.3
    magic_barrier = intg * 9

    crit_rate = min(50, dex * 0.05)  # giới hạn 50%
    crit_dmg = 150 + dex * 0.1     # % sát thương chí mạng
    speed = dex * 0.3 + 50
    counter = dex * 0.6 + str_ * 0.2
    counter_resist = vit * 0.2
    accuracy = 100 + dex * 1.3
    evasion = dex * 0.6 + intg * 0.2
    effect_res = min(vit * 0.02 + intg * 0.02, 100) 

    stats = {
        "max_hp": max_hp,
        "mana": mana,
        "stamina": stamina,
        "phys_atk": phys_atk,
        "magic_atk": magic_atk,
        "phys_def": phys_def,
        "magic_def": magic_def,
        "magic_barrier": magic_barrier,
        "crit_rate": crit_rate,
        "crit_dmg": crit_dmg,
        "speed": speed,
        "counter": counter,
        "counter_resist": counter_resist,
        "accuracy": accuracy,
        "evasion": evasion,
        "effect_res": effect_res,
        "phys_pen": 0,
        "magic_pen": 0,
        "lifesteal_percent":0,
        "manasteal_percent":0,
        "mana_regen":0,
        "stamina_regen":0
    }

    stats = process_buffs(boss, stats)
    return stats

def get_main_attributes_text(item, player_class="warrior"):
    item_id = item.get("item_id")
    base_data = EQUIPMENT_CATALOG.get(item_id, {})

    slot = base_data.get("slot", item.get("slot", ""))
    power = item.get("power", 1)
    level = item.get("level", 0)
    effective_power = power * (1 + 0.05 * level)

    attack_type = base_data.get("attack_type", "physical")
    weapon_type = base_data.get("weapon_type", "")

    vi_name = {
        "weapon_damage": "🗡️Sát thương vũ khí",
        "phys_atk": "⚔️ Tấn công vật lý",
        "magic_atk": "🔮 Tấn công phép",
        "phys_def": "🛡️ Phòng thủ vật lý",
        "magic_def": "🌀 Phòng thủ phép",
        "max_hp": "❤️ Máu tối đa",
        "crit_rate": "💥 Tỉ lệ chí mạng",
        "speed": "⚡ Tốc độ",
        "evasion": "🕶️ Né tránh",
        "lck": "🍀 May mắn",
        "str": "💪 Sức mạnh",
        "dex": "🎯 Nhanh nhẹn",
        "int": "🧠 Trí tuệ",
        "vit": "🛡️ Thể lực",
        "sen": "🧘 Cảm nhận",
        "accuracy": "🎯 Chính xác",
        "counter": "🌀 Phản đòn",
        "counter_resist": "🛡️ Kháng phản đòn",
        "magic_barrier": "🧿 Khiên phép",
        "mana": "🧠 Mana",
        "stamina": "⚡ Thể lực",
        "crit_dmg": "🔪 Sát thương chí mạng",
        "lifesteal_percent": "💉 Hút máu",
        "manasteal_percent": "💧 Hút mana",
        "phys_pen": "🗡️ Xuyên giáp vật lý",
        "magic_pen": "🔮 Xuyên giáp phép",
        "ammo": "🔫 Đạn",
        "faith": "🙏 Niềm tin"
    }

    stat_lines = []

    if slot == "weapon":
        dmg = int(effective_power * (42 if attack_type == "magic" else 34))
        stat_lines.append(f"• {vi_name['weapon_damage']}: **+{dmg}**")

        stat_lines.append(f"• {vi_name['accuracy']}: **+{int(effective_power * 60)}**")
        
        if weapon_type == "shield":
            stat_lines.append(f"• {vi_name['phys_def']}: **+{int(effective_power * 200)}**")
            stat_lines.append(f"• {vi_name['counter']}: **+{int(effective_power * 12720)}**")
            if player_class == "paladin":
                stat_lines.append(f"• {vi_name['faith']}: **+{dmg * 8:.0f}**")

        if weapon_type in ("sword", "greatsword") and player_class == "paladin":
            stat_lines.append(f"• {vi_name['faith']}: **+{dmg * 8:.0f}**")

        if weapon_type in ("bow", "crossbow"):
            stat_lines.append(f"• {vi_name['accuracy']}: **+{int(effective_power * 100)}**")

        if weapon_type in ("sword", "blade") and attack_type == "magic" and player_class == "xianxia":
            stat_lines.append(f"• {vi_name['accuracy']}: **+{int(effective_power * 100)}**")

        if weapon_type == "spear" and player_class == "jiangwu":
            stat_lines.append(f"• {vi_name['phys_pen']}: **+{int(effective_power * 200)}**")

        if player_class == "dancer" and weapon_type == "chakram":
            stat_lines.append(f"• {vi_name['evasion']}: **+{int(100 * effective_power)}**")

        if player_class == "rogue" and weapon_type == "dagger":
            stat_lines.append(f"• {vi_name['crit_dmg']}: **+{round(0.22 * effective_power, 2)}**")

        if player_class == "cleric" and weapon_type == "pendant":
            stat_lines.append(f"• {vi_name['faith']}: **+{dmg * 8:.0f}**")

        if weapon_type == "revolver":
            stat_lines.append(f"• {vi_name['ammo']}: **6**")
            stat_lines.append(f"• {vi_name['phys_pen']}: **+{int(effective_power * 200)}**")
            stat_lines.append(f"• {vi_name['magic_pen']}: **+{int(effective_power * 200)}**")

    elif slot == "armor":
        stat_lines.append(f"• {vi_name['max_hp']}: **+{int(effective_power * 1870)}**")
        stat_lines.append(f"• {vi_name['phys_def']}: **+{int(effective_power * 200)}**")
        stat_lines.append(f"• {vi_name['magic_def']}: **+{int(effective_power * 110)}**")

    elif slot == "helmet":
        stat_lines.append(f"• {vi_name['max_hp']}: **+{int(effective_power * 1420)}**")

    elif slot == "glove":
        stat_lines.append(f"• {vi_name['crit_rate']}: **+{round(effective_power * 5, 1)}%**")

    elif slot == "boots":
        stat_lines.append(f"• {vi_name['speed']}: **+{int(effective_power * 10)}**")
        stat_lines.append(f"• {vi_name['evasion']}: **+{round(effective_power * 30, 1)}**")

    elif slot == "ring":
        stats = base_data.get("stat", [])
        for stat in stats:
            name = vi_name.get(stat, stat.upper())
            percent = round(power * 5 * (1 + 0.05 * level), 1)
            stat_lines.append(f"• {name}: **+{percent}%**")

    else:
        stat_lines.append("Không xác định thuộc tính chính.")

    return "\n".join(stat_lines)

def process_buffs(entity, stats):
    updated = stats.copy()
    seen_special = set()  # để theo dõi các hiệu ứng đặc biệt đã áp dụng

    for buff in entity.get("active_buffs", []):
        stat = buff["stat"]
        amt = buff["amount"]
        is_percent = buff.get("is_percent", False)

        # ✅ Ngăn trùng lặp hiệu ứng đặc biệt
        if stat in {
            "illusion", "perfect_counter", "blindness", "weaken", 
            "oblivion", "berserker", "status_immune", "confusion", "physical_immune",
            "senseless", "supernatural", "ammo_refill", "armor_break", "resurrect", "silence"
        }:
            if stat in seen_special:
                continue  # Bỏ qua nếu đã xử lý hiệu ứng này rồi
            seen_special.add(stat)

        # 🔄 Xử lý hiệu ứng đặc biệt
        if stat == "illusion":
            updated["evasion"] = updated.get("evasion", 0) + 999999

        elif stat == "perfect_counter":
            updated["counter"] = updated.get("phys_atk", 0)*20

        elif stat == "blindness":
            updated["accuracy"] = 0

        elif stat == "weaken":
            updated["phys_atk"] = int(updated.get("phys_atk", 0) * 0.5)

        elif stat == "oblivion":
            updated["magic_atk"] = int(updated.get("magic_atk", 0) * 0.5)

        elif stat == "berserker":
            updated["phys_atk"] = int(updated.get("phys_atk", 0) * 1.5)
            updated["phys_def"] = int(updated.get("phys_def", 0) * 0.5)

        elif stat == "status_immune":
            updated["effect_res"] = 100
        
        elif stat == "confusion":
            updated["magic_def"] = int(updated.get("magic_def", 0) * 0.5)
            updated["phys_def"] = int(updated.get("phys_def", 0) * 0.5)

        elif stat == "senseless":
            updated["manasteal_percent"] = 0
            updated["lifesteal_percent"] = 0

        elif stat == "supernatural":
            updated["phys_atk"] = int(updated.get("phys_atk", 0)) + (int(updated.get("mana", 0) / 10))
            updated["magic_atk"] = int(updated.get("magic_atk", 0)) + int(updated.get("phys_atk", 0))
        
        elif stat == "ammo_refill":
            updated["ammo"] = 6
        
        elif stat == "armor_break":
            updated["phys_pen"] = int(updated.get("phys_pen", 0)) + 2000
            updated["magic_pen"] = int(updated.get("magic_pen", 0)) + 2000

        elif stat == "mana_regen_percent":
            updated["mana_regen"] = updated.get("mana_regen", 0) + int((updated.get("mana", 0)) * amt / 100)

        # 🔄 Xử lý buff thường
        elif stat in updated:
            if is_percent:
                updated[stat] = max(int(updated[stat] * (1 + amt / 100)), 0)
            else:
                updated[stat] = max(updated[stat] + amt, 0)
        if updated.get("hp", 0) < 0:
            updated["hp"] = 1 
        if updated.get("mana", 0) < 0:
            updated["mana"] = 0
    return updated

EFFECT_LABELS_VI = {


    "str": "💪 Sức mạnh",
    "dex": "🎯 Nhanh nhẹn",
    "vit": "🛡️ Thể lực",
    "int": "🧠 Trí lực",
    "lck": "🍀 May mắn",
    "sen": "🧘 Cảm nhận",

    "phys_atk": "⚔️ Tấn công vật lý",
    "magic_atk": "🔥 Tấn công phép",
    "phys_def": "🛡️ Phòng thủ vật lý",
    "magic_def": "🪄 Phòng thủ phép",

    "weapon_damage": "🗡️ Sát thương vũ khí",
    "attack_count": "Lần tấn công",
    "crit_rate": "💢 Tỉ lệ chí mạng",
    "crit_dmg": "💥 Sát thương chí mạng",
    "speed": "💨 Tốc độ",
    "max_hp": "❤️ HP tối đa",
    "hp": "❤️ HP",
    "mana": "🧠 Mana",
    "stamina": "💪 Stamina",
    "accuracy": "🎯 Chính xác",
    "evasion": "🩸 Né tránh",

    "counter": "🔁 Phản kích",
    "counter_resist": "⛔ Kháng phản kích",
    "effect_res": "🧬 Kháng hiệu ứng",

    "phys_pen": "🗡️ Xuyên giáp vật lý",
    "magic_pen": "🔮 Xuyên giáp phép",
    "lifesteal_percent": "❤️‍🩹 Hút HP",
    "manasteal_percent": "🔋 Hút MP",
    "faith": "Đức tin",

    "gold_bonus": "💰 Tăng vàng nhận được",
    "xp_bonus": "📚 Tăng kinh nghiệm",
    "drop_bonus": "🎁 Tăng tỉ lệ rơi đồ",
    "appraisal_bonus": "🔍 Tăng tỉ lệ giám định hiếm",
    "magic_barrier": "Khiên phép",
    "mana_regen": "Hồi phục mana",
    "hp_regen": "Hồi phục máu",
    "mana_regen_percent": "Hồi phục phần trăm mana",
    "stamina_regen": "Hồi phục thể lực",
    "aggro": "Khiêu khích",
    "effect_pierce": "Thấu rõ",
    "illusion" : "Ảo ảnh",
    "perfect_counter": "Phản kích tuyệt đối",
    "blindness": "Mù",
    "weaken": "Suy yếu",
    "oblivion": "Lãng quên",
    "berserker": "Cuồng nộ",
    "status_immune": "Miễn dịch",
    "confusion": "Hỗn loạn",
    "senseless": "Vô giác",
    "physical_immune": "Miễn vật lý",
    "magical_immune": "Miễn phép thuật",
    "supernatural": "Siêu nhiên",
    "armor_break": "Xuyên phá",
    "revive": "Hồi sinh",
    "resurrect": "Cải tử hoàn sinh",
    "weapon_damage_sword": "Tăng sát thương kiếm",
    "weapon_damage_greatsword": "Tăng sát thương trọng kiếm",
    "weapon_damage_axe": "Tăng sát thương rìu",
    "weapon_damage_bow": "Tăng sát thương cung",
    "weapon_damage_crossbow": "Tăng sát thương nỏ",
    "weapon_damage_dagger": "Tăng sát thương dao găm",
    "weapon_damage_blade": "Tăng sát thương đao",
    "weapon_damage_spear": "Tăng sát thương cán dài",
    "weapon_damage_charkam": "Tăng sát thương luân phi tiêu",
    "weapon_damage_revolver": "Tăng sát thương súng",
    "weapon_damage_shield": "Tăng sát thương khiên",
    "weapon_damage_staff": "Tăng sát thương gậy phép",
    "weapon_damage_book": "Tăng sát thương pháp khí",
    "weapon_damage_pendant": "Tăng sát thương dây chuyền"
}

WEAPON_TYPE_LABELS_VI = {
    "sword": "kiếm",
    "greatsword": "đại kiếm",
    "axe": "rìu",
    "bow": "cung",
    "crossbow": "nỏ",
    "dagger": "dao găm",
    "spear": "thương",
    "staff": "trượng",
    "shield": "khiên",
    "book": "sách phép",
    "blade": "đao",
    "chakram": "luân phi tiêu",
    "revolver": "súng",
    "pendant": "dây chuyền",
    "any": "mọi loại vũ khí"
}

def calculate_scaled_effect(value_per_level, level):
    result = 0
    for lv in range(1, level + 1):
        if lv <= 10:
            result += value_per_level
        elif lv <= 20:
            result += value_per_level * 2
        else:
            result += value_per_level * 3
    return result

def pplayer_gain_exp(p, amount):
    if amount <= 0:
        return ""

    level_up_msg = ""
    msg = ""

    if p["level"] < 300:
        p["xp"] += amount
    else:
        p["potential_xp"] = p.get("potential_xp", 0) + amount

    if p["level"] < 300:
        while p["xp"] >= calculate_attributes(p)["xp_required"]:
            p["xp"] -= calculate_attributes(p)["xp_required"]
            p["level"] += 1
            p["unspent_points"] = p.get("unspent_points", 0) + 3
            level_up_msg += f"\n⬆️ **{p['name']}** đã lên cấp {p['level']}!"
    if p["level"] >= 300:
        while p.get("potential_xp", 0) >= p.get("potential_xp_required", 500 + p.get("potential_level", 0) * 300):
            p["potential_xp"] -= p.get("potential_xp_required", 500 + p.get("potential_level", 0) * 300)
            p["potential_level"] = p.get("potential_level", 0) + 1
            level_up_msg += f"\n🌟 **{p['name']}** đã tăng **Cấp Tiềm Năng** lên {p['potential_level']}!"

    return f"🎓 Bạn đã nhận **{amount} XP** từ vật phẩm huấn luyện!{level_up_msg}"
