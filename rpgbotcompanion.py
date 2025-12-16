import random
import json

import discord

from rpgbotequipment import EFFECT_LABELS_VI, RARITY_COLORS, calculate_boss_attributes_full, calculate_scaled_effect, process_buffs

with open("companions.json", "r", encoding="utf-8") as f:
    companion_catalog = json.load(f)

with open("companionpassives.json", "r", encoding="utf-8") as f:
    skills_data = json.load(f)

with open("passives.json", "r", encoding="utf-8") as f:
    passive_skills = json.load(f)

RARITY_SCALE = {
    "common": 1.0,
    "uncommon": 1.05,
    "rare": 1.1,
    "epic": 1.2,
    "legendary": 1.3
}

CLASS_DISTRIBUTION = {
    "Guardian": { "str": 0.4, "dex": 0.1, "int": 0.1, "vit": 0.4, "sen": 0.1 },
    "Sage":     { "str": 0.1, "dex": 0.1, "int": 0.5, "vit": 0.15, "sen": 0.2 },
    "Striker":  { "str": 0.3, "dex": 0.5, "int": 0.1, "vit": 0.1, "sen": 0.1 },
    "Sensate": { "str": 0.05, "dex": 0.15, "int": 0.2, "vit": 0.2, "sen": 0.4 }
}

def apply_passive_skills_to_companion(companion, base_stats, final_stats=None):
    final_stats = final_stats or {}
    for passive in companion.get("passives", []):
        skill_id = passive.get("id")
        level = passive.get("level", 1)
        skill = skills_data.get(skill_id)
        if not skill:
            continue

        effects = skill.get("effects_per_level", {})
        for attr, value in effects.items():
            bonus = calculate_scaled_effect(value, level)
            if attr in ["str", "dex", "int", "vit", "sen"]:
                base_stats[attr] = base_stats.get(attr, 0) + bonus
            else:
                final_stats[attr] = final_stats.get(attr, 0) + bonus
    return base_stats, final_stats

def calculate_companion_attributes(companion):
    cls = companion["class"]
    rarity = companion.get("rarity", "common").lower()
    talent = companion.get("talent", 1)
    level = companion.get("level", 1)

    # Scale tổng điểm theo cấp và thiên phú
    total_points = level * talent * RARITY_SCALE.get(rarity, 1.0)

    # Phân bố điểm theo class
    dist = CLASS_DISTRIBUTION.get(cls, {})
    final_stats = {}
    for stat in ["str", "dex", "int", "vit", "sen"]:
        portion = dist.get(stat, 0)
        final_stats[stat] = int(total_points * portion)


    return final_stats

def calculate_companion_full_stats(companion, player=None):
    base_stats = calculate_companion_attributes(companion)
    final_stats = {}

    # Áp dụng passive của đồng hành
    base_stats, final_stats = apply_passive_skills_to_companion(companion, base_stats, final_stats)

    # Áp dụng passive của người chơi (nếu có)
    if player:
        for skill_id, level in player.get("passive_skills", {}).items():
            skill = passive_skills.get(skill_id)
            if not skill:
                continue
            effects = skill.get("effects_per_level", {})
            for key, value in effects.items():
                bonus = calculate_scaled_effect(value, level)
                if key.startswith("companion_"):
                    stat = key.replace("companion_", "")
                    if stat in ["str", "dex", "int", "vit", "sen"]:
                        base_stats[stat] = base_stats.get(stat, 0) + bonus
                    else:
                        final_stats[stat] = final_stats.get(stat, 0) + bonus

    # Trích xuất stat để tính toán chỉ số phụ
    str_val = base_stats["str"]
    dex_val = base_stats["dex"]
    int_val = base_stats["int"]
    vit_val = base_stats["vit"]
    sen_val = base_stats["sen"]

    # Tính toán chỉ số phụ
    full_stats = {
        **base_stats,
        "max_hp": 100 + vit_val * 28 + sen_val * 11 + str_val * 7,
        "mana": 50 + int_val * 14 + sen_val * 16,
        "stamina": 50 + str_val * 2.5,
        "weapon_damage": 0,
        "phys_atk": 10 + str_val * 3.5 + dex_val * 2.2,
        "magic_atk": 10 + int_val * 5 + sen_val * 2.5,
        "phys_def": 5 + vit_val * 3,
        "magic_def": int_val + vit_val + sen_val * 3,
        "crit_rate": 5 + dex_val * 0.01,
        "crit_dmg": 1.5 + dex_val * 0.002,
        "speed": 10 + dex_val * 2,
        "magic_barrier": int_val * 2 + sen_val * 4,
        "counter": 50 + vit_val * 5,
        "counter_resist": 50 + sen_val * 5,
        "accuracy": 100 + (int_val if companion["class"].lower() == "sage" else dex_val),
        "evasion": dex_val * 0.9 + sen_val * 0.3,
        "aggro": 100,
        "lifesteal_percent": 0,
        "manasteal_percent": 0,
        "effect_res": min(100, int_val * 0.02 + vit_val * 0.02),
        "phys_pen": 0,
        "magic_pen": 0,
        "attack_count": 1,
        "mana_regen": 0,
        "stamina_regen":0,
        "hp_regen": 0,
        "weapon_damage": 0
    }
    for c in companion_catalog:
        if c["id"] == companion["id"]:
            full_stats["attack_count"] = c.get("attack_count", 1)
            full_stats["weapon_damage"] = c.get("damage_scale", 1) * 100
            break


    # Cộng thêm các chỉ số phụ từ passive
    for stat, value in final_stats.items():
        full_stats[stat] = full_stats.get(stat, 0) + value
    full_stats = process_buffs(companion, full_stats)

    return full_stats


RARITY_POOL = {
    "common": 42,
    "uncommon": 39,
    "rare": 10,
    "epic": 8,
    "legendary": 1
}

TALENT_RANGE_BY_RARITY = {
    "common": (1, 6),
    "uncommon": (3, 7),
    "rare": (5, 8),
    "epic": (7, 10),
    "legendary": (7, 10)
}

def generate_random_companion(player):
    # Chọn phẩm chất theo tỉ lệ
    rarities = list(RARITY_POOL.keys())
    weights = list(RARITY_POOL.values())
    chosen_rarity = random.choices(rarities, weights=weights, k=1)[0]

    # Random ID từ catalog
    chosen_id = random.choice([c["id"] for c in companion_catalog])

    # Gọi receive_companion
    companion_struct = {
        "id": chosen_id,
        "rarity": chosen_rarity
    }
    return receive_companion(player, companion_struct)

def receive_companion(player, companion_struct):
    # Tìm companion gốc từ catalog
    comp = next((c for c in companion_catalog if c["id"] == companion_struct["id"]), None)
    if not comp:
        return None  # Companion không tồn tại

    min_talent, max_talent = TALENT_RANGE_BY_RARITY.get(companion_struct["rarity"], (1, 10))
    talent = random.randint(min_talent, max_talent)

    # Tạo bản sao companion mới
    new_companion = {
        "id": comp["id"],
        "name": companion_struct.get("name", comp["name"]),
        "class": comp["class"],
        "rarity": companion_struct["rarity"],  # Dùng rarity được truyền vào
        "talent": talent,
        "level": 1,
        "passives": [],
        "offensives": [],
        "xp": 0
    }

    # ✅ Tính các chỉ số cơ bản
    attr = calculate_companion_attributes(new_companion)
    new_companion.update(attr)  # Thêm str, dex, int, vit vào

    # ✅ Gắn kỹ năng độc nhất (nếu có)
    if "unique_skill_id" in comp:
        with open("companion_uniqueskills.json", "r", encoding="utf-8") as f:
            companion_skills = json.load(f)
        skill_id = comp["unique_skill_id"]
        skill = companion_skills.get(skill_id)
        if skill:
            skill_with_id = {**skill, "id": skill_id}
            new_companion["offensives"] = [skill_with_id]

    # Thêm vào danh sách companion của player

    return new_companion

def get_companion_by_index(player, index):
    companions = player.get("companions", [])
    if 0 <= index <= len(companions):
        return companions[index]
    return None

from discord import Embed

CLASS_LABELS = {
    "Striker": "Tiền đạo",
    "Guardian": "Hộ vệ",
    "Sage": "Hiền triết",
    "Sensate": "Giác ngộ"
}


def create_companion_embed(companion):
    # 👉 Tính chỉ số đầy đủ (base + passive + phụ)
    full_stats = calculate_companion_full_stats(companion)

    # 👉 Trích base stat từ kết quả đã tính
    base_stats = {k: full_stats.get(k, 0) for k in ["str", "dex", "int", "vit", "sen"]}

    embed = discord.Embed(
        title=f"🧬 Thông tin đồng hành: {companion['name']}",
        description=(
            f"🔹 Hệ phái: **{CLASS_LABELS.get(companion['class'], companion['class'].title())}**\n"
            f"🔹 Độ hiếm: **{RARITY_COLORS.get(companion['rarity'], companion['rarity'].capitalize())}**\n"
            f"🔹 Thiên phú: **{companion['talent']}**\n"
            f"🔹 Cấp: **{companion['level']}**\n"
            f"🔹 Kinh nghiệm: **{companion['xp']}**"
        ),
        color=discord.Color.teal()
    )

    embed.add_field(
        name="⚔️ Chỉ số cơ bản",
        value=(
            f"💪 Sức mạnh (STR): `{base_stats['str']}` | 🎯 Nhanh nhẹn (DEX): `{base_stats['dex']}` | "
            f"🧠 Trí lực (INT): `{base_stats['int']}` | 🛡️ Thể lực (VIT): `{base_stats['vit']}` | "
            f"🧘 Cảm nhận (SEN): `{base_stats['sen']}`"
        ),
        inline=False
    )

    # Chiến đấu
    embed.add_field(
        name="🛡️ Thuộc tính chiến đấu",
        value=(
            f"❤️ HP tối đa: `{full_stats['max_hp']}` | 🧠 Mana: `{full_stats['mana']}` | 💪 Stamina: `{full_stats['stamina']}`\n"
            f"🔁 Lần tấn công: {full_stats['attack_count']}\n"
            f"⚔️ Tấn công vật lý: `{int(full_stats['phys_atk'])}` | 🔮 Tấn công phép: `{int(full_stats['magic_atk'])}`\n"
            f"🛡️ Phòng thủ vật lý: `{int(full_stats['phys_def'])}` | 🌀 Phòng thủ phép: `{int(full_stats['magic_def'])}`"
        ),
        inline=False
    )

    # Phụ trợ
    embed.add_field(
        name="🎯 Khả năng hỗ trợ",
        value=(
            f"💢 Tỉ lệ chí mạng: `{full_stats['crit_rate']:.1f}%` | 💥 Sát thương chí mạng: `{full_stats['crit_dmg']:.2f}x`\n"
            f"💨 Tốc độ: `{int(full_stats['speed'])}` | 🌀 Khiên phép: `{int(full_stats['magic_barrier'])}`\n"
            f"🔁 Phản kích: `{full_stats['counter']}` | ⛔ Kháng phản kích: `{full_stats['counter_resist']}`\n"
            f"🎯 Chính xác: `{int(full_stats['accuracy'])}` | 🩸 Né tránh: `{int(full_stats['evasion'])}`\n"
            f"❤️‍🩹 Hút HP: `{round(full_stats.get('lifesteal_percent', 0),2)}%` | 🔋 Hút MP: `{round(full_stats.get('manasteal_percent', 0),2)}%`\n"
            f"🧬 Kháng hiệu ứng: `{full_stats.get('effect_res', 0)}%`"
        ),
        inline=False
    )

    return embed


def create_passive_skill_embed(companion):
    embed = discord.Embed(
        title=f"📘 Kỹ năng bị động của {companion['name']}",
        color=discord.Color.blue()
    )

    if not companion.get("passives"):
        embed.description = "❌ Không có kỹ năng bị động nào."
        return embed

    for p in companion["passives"]:
        skill = skills_data.get(p["id"])
        if skill:
            name = skill["name"]
            desc = skill.get("desc", "Không có mô tả.")
            level = p["level"]
            effects = skill.get("effects_per_level", {})

            effect_lines = []
            for attr, value_per_level in effects.items():
                total_value = calculate_scaled_effect(value_per_level, level)
                attr_label = EFFECT_LABELS_VI.get(attr, attr)
                effect_lines.append(f"- {attr_label}: +{total_value}")

            embed.add_field(
                name=f"🔸 {name} (Lv {level})",
                value=f"{desc}\n" + "\n".join(effect_lines),
                inline=False
            )

    return embed


def create_offensive_skill_embed(companion):
    # Load kỹ năng thường
    with open("companionskills.json", "r", encoding="utf-8") as f:
        normal_skills = json.load(f)

    # Load kỹ năng độc quyền
    with open("companion_uniqueskills.json", "r", encoding="utf-8") as f:
        unique_skills = json.load(f)

    offensives = companion.get("offensives", [])
    if not offensives:
        return discord.Embed(
            title="❌ Không có kỹ năng chủ động nào",
            color=discord.Color.red()
        )

    embed = discord.Embed(
        title=f"🗡️ Kỹ năng chủ động của {companion['name']}",
        color=discord.Color.orange()
    )

    for skill_entry in offensives:
        skill_id = skill_entry["id"] if isinstance(skill_entry, dict) else skill_entry

        # Ưu tiên tìm trong unique, sau đó fallback sang thường
        skill = unique_skills.get(skill_id) or normal_skills.get(skill_id)
        if not skill:
            embed.add_field(name=f"❌ `{skill_id}`", value="Không tìm thấy kỹ năng này.", inline=False)
            continue

        name_line = f"🎯 **{skill['name']}** (`{skill_id}`)"
        desc = skill.get("desc", "Không có mô tả.")
        cost = []
        if "mana_cost" in skill:
            cost.append(f"💠 {skill['mana_cost']} mana")
        if "stamina_cost" in skill:
            cost.append(f"⚡ {skill['stamina_cost']} stamina")
        scale = f"📈 {int(skill['scale'] * 100)}%" if "scale" in skill else ""

        buffs = []
        if "support" in skill:
            for effect in skill["support"]:
                amount = f"{effect['amount']}%" if effect.get("is_percent") else str(effect["amount"])
                buffs.append(f"➕ {EFFECT_LABELS_VI.get(effect['stat'], '???')} +{amount} ({effect['duration']} lượt)")
        if "debuff" in skill:
            for effect in skill["debuff"]:
                amount = f"{effect['amount']}%" if effect.get("is_percent") else str(effect["amount"])
                buffs.append(f"➕ {EFFECT_LABELS_VI.get(effect['stat'], '???')} {amount} ({effect['duration']} lượt)")

        value = f"{desc}\n" + "\n".join(cost + [scale] + buffs)
        embed.add_field(name=name_line, value=value, inline=False)

    return embed


def get_battle_companion(player):
    return player.get("battle_companion", {}).get("data")

def is_offensive_skill(skill):
    return skill["type"] in ["phys", "magic", "support"]

def load_companion_skills():
    with open("companionskills.json", "r", encoding="utf-8") as f:
        return json.load(f)
def load_comp_passive_skills():
    with open("companionpassives.json", "r", encoding="utf-8") as f:
        return json.load(f)
import random

async def companion_attack(companion, boss, owner):
    if companion.get("hp", 0) <= 0:
        return f"💀 Đồng hành **{companion['name']}** đã bị hạ gục!\n"
    comp_stats = calculate_companion_full_stats(companion)
    if any(buff.get("stat") == "silence" for buff in companion.get("active_buffs", [])):
        return f"🤐 **{companion['name']}** bị câm lặng và không thể tấn công trong lượt này!\n"

    msg = f"🐾 **{companion['name']}** tấn công:\n"

    with open("companionskills.json", "r", encoding="utf-8") as f1, \
         open("companion_uniqueskills.json", "r", encoding="utf-8") as f2:
        skill_db = json.load(f1)
        skill_db.update(json.load(f2))

    skills = companion.get("skills", companion.get("offensives", []))
    skill_index = companion.get("skill_index", 0)
    chosen_skill = None
    for offset in range(len(skills)):
        i = (skill_index + offset) % len(skills)
        skill = skills[i]
        skill_id = skill.get("id") if isinstance(skill, dict) else skill
        skill_data = skill_db.get(skill_id)
        if not skill_data:
            continue
        if skill_data["type"] == "magic" and companion.get("mana", 0) < skill_data.get("mana_cost", 0):
            continue
        if skill_data["type"] == "phys" and companion.get("stamina", 0) < skill_data.get("stamina_cost", 0):
            continue
        chosen_skill = skill_data
        companion["skill_index"] = (i + 1) % len(skills)
        break

    buff_msgs = []
    hasbuff = False
    if chosen_skill and "support" in chosen_skill and chosen_skill["type"] != "support":
        for buff in chosen_skill.get("support", []):
            effect = {
                "stat": buff["stat"],
                "amount": buff["amount"],
                "is_percent": buff.get("is_percent", False),
                "duration": buff.get("duration", 2)
            }
            companion.setdefault("active_buffs", []).append(effect.copy())
            label = EFFECT_LABELS_VI.get(buff["stat"], buff["stat"])
            buff_msgs.append(f"{label}+{buff['amount']}{'%' if buff.get('is_percent', False) else ''} ({buff['duration']} lượt)")
        hasbuff = True

    total_dmg = 0
    crit_count = 0
    hit_count = 0
    attack_count = comp_stats.get("attack_count", 1)
    boss_stats = calculate_boss_attributes_full(boss)
    if chosen_skill:
        msg += f"🗡️ Dùng **{chosen_skill['name']}**:\n"
        if chosen_skill["type"] == "support":
            companion["mana"] -= chosen_skill["mana_cost"]
            if not hasbuff:
                buff_msgs = []
                for buff in chosen_skill.get("support", []):
                    stat = buff["stat"]
                    amount = buff.get("amount", 0)
                    duration = buff.get("duration", 2)
                    is_percent = buff.get("is_percent", False)

                    # ✅ Xử lý revive
                    if stat == "revive":
                        if owner and owner.get("hp", 0) > 0:
                            buff_msgs.append(f"⚠️ **{owner['name']}** đang sống, không thể hồi sinh!")
                        else:
                            revived = 1000
                            owner["hp"] = revived
                            if boss:
                                boss.setdefault("hp_by", {})[str(owner.get("id", "unknown"))] = revived
                            buff_msgs.append(f"✨ **{owner['name']}** hồi sinh với {revived} HP!")
                    else:
                        effect = {
                            "stat": stat,
                            "amount": amount,
                            "is_percent": is_percent,
                            "duration": duration
                        }
                        if owner and owner.get("hp", 0) > 0:
                            owner.setdefault("active_buffs", []).append(effect.copy())
                        label = EFFECT_LABELS_VI.get(stat, stat)
                        buff_msgs.append(f"{label}+{amount}{'%' if is_percent else ''} ({duration} lượt)")
                msg += f"✨ Hiệu ứng: {', '.join(buff_msgs)}\n"
            return msg

        if chosen_skill["type"] == "magic":
            companion["mana"] -= chosen_skill.get("mana_cost", 0)
            base_dmg = comp_stats["magic_atk"] * chosen_skill["scale"]
            reduction = calculate_damage_reduction(boss_stats["magic_def"], comp_stats.get("magic_pen", 0))
        else:
            companion["stamina"] -= chosen_skill.get("stamina_cost", 0)
            base_dmg = comp_stats["phys_atk"] * chosen_skill["scale"]
            reduction = calculate_damage_reduction(boss_stats["phys_def"], comp_stats.get("phys_pen", 0))
    else:
        msg += f"🗡️ Đánh thường:\n"
        base_dmg = comp_stats["phys_atk"]
        reduction = calculate_damage_reduction(boss_stats["phys_def"], comp_stats.get("phys_pen", 0))

    for _ in range(attack_count):
        if random.random() > comp_stats.get("accuracy", 100) / (comp_stats.get("accuracy", 100) + boss_stats.get("evasion", 0)):
            continue
        hit_count += 1
        hit_dmg = base_dmg
        if random.random() < comp_stats.get("crit_rate", 0) / 100:
            hit_dmg *= comp_stats.get("crit_dmg", 1.5)
            crit_count += 1
        total_dmg += int(hit_dmg * (1 - reduction))

    barrier = boss.get("magic_barrier", 0)
    if chosen_skill and chosen_skill["type"] == "magic" and barrier > 0:
        if total_dmg <= barrier:
            boss["magic_barrier"] -= total_dmg
            buff_msgs.append(f"🛡️ Khiên phép hấp thụ hết ({boss['magic_barrier']} còn)")
            total_dmg = 0
        else:
            boss["magic_barrier"] = 0
            total_dmg -= barrier
            buff_msgs.append("🛡️ Khiên phép bị phá!")
    total_dmg = min(boss["current_hp"], total_dmg)
    boss["current_hp"] -= total_dmg
    lifesteal = int(total_dmg * comp_stats.get("lifesteal_percent", 0) / 100)
    manasteal = int(total_dmg * comp_stats.get("manasteal_percent", 0) / 100)
    if lifesteal > 100:
        buff_msgs.append(f"❤️ Hút {lifesteal} HP")
    if manasteal > 100:
        buff_msgs.append(f"💠 Hút {manasteal} mana")
    companion["hp"] = min(comp_stats["max_hp"], companion.get("hp", comp_stats["max_hp"]) + lifesteal)
    companion["mana"] = min(comp_stats["mana"], companion.get("mana", comp_stats["mana"]) + manasteal)

    if total_dmg > 0:
        msg += f"🗡️ ({hit_count}/{attack_count} trúng, {crit_count} chí mạng): {total_dmg} sát thương!\n"
    if buff_msgs:
        msg += f"✨ Hiệu ứng: {', '.join(buff_msgs)}\n"

    if chosen_skill:
        debuff_msgs = []
        for debuff in chosen_skill.get("debuff", []):
            if random.random() < boss_stats.get("effect_res", 0) / 100:
                debuff_msgs.append(f"🛡️ Kháng **{EFFECT_LABELS_VI.get(debuff['stat'], debuff['stat'])}**")
                continue
            boss.setdefault("active_buffs", []).append({
                "stat": debuff["stat"],
                "amount": debuff["amount"],
                "is_percent": debuff.get("is_percent", False),
                "duration": debuff.get("duration", 2)
            })
            label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
            debuff_msgs.append(f"{label}{debuff['amount']} ({debuff['duration']} lượt)")
        if debuff_msgs:
            msg += f"🧪 Debuff: {', '.join(debuff_msgs)}\n"

    companion["stamina"] = min(comp_stats["stamina"], companion.get("stamina", comp_stats["stamina"]) + 50)
    return msg

def calculate_damage_reduction(defense, penetration=0, K=2000):
    effective_def = max(0, defense - penetration)
    return effective_def / (effective_def + K)

def xp_required(level):
    return 100 + (level - 1) * 37 * level


def give_companion_exp(companion_data, amount: int) -> str:
    """
    Cho đồng hành nhận EXP và xử lý lên cấp nếu đủ.
    Trả về chuỗi thông báo.
    """
    companion_data["xp"] = companion_data.get("xp", 0) + amount
    level_up_msg = ""

    while companion_data["xp"] >= xp_required(companion_data.get("level", 1)):
        companion_data["xp"] -= xp_required(companion_data.get("level", 1))
        companion_data["level"] = companion_data.get("level", 1) + 1
        calculate_companion_full_stats(companion_data)
        level_up_msg += f"\n✨ Đồng hành **{companion_data['name']}** đã lên cấp {companion_data['level']}!"

    return f"\n🎓 Đồng hành **{companion_data['name']}** nhận {amount:,} XP!{level_up_msg}"
