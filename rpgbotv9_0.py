import copy
import math
import time
from typing import Optional
import discord
from discord import Embed, Interaction, ui
from discord.ui import View, Button
from discord import app_commands
from discord.ext import tasks
import asyncio, random, json, os
from rpgbotbattletower import create_battle_tower_boss, get_challenge_leaderboard
from rpgbotcompanion import CLASS_DISTRIBUTION, CLASS_LABELS, RARITY_SCALE, calculate_companion_attributes, calculate_companion_full_stats, companion_attack, create_companion_embed, create_offensive_skill_embed, create_passive_skill_embed, generate_random_companion, get_battle_companion, get_companion_by_index, give_companion_exp, is_offensive_skill, load_comp_passive_skills, load_companion_skills, receive_companion
import rpgbotcompanion
from rpgbotequipment import EFFECT_LABELS_VI, LOCKED_STAT_MULTIPLIER, LOCKED_STAT_TABLE, RARITY_COLORS_RGB, RARITY_COLORS, WEAPON_TYPE_LABELS_VI, calculate_attributes, calculate_max_durability, calculate_scaled_effect, get_main_attributes_text, give_equipment,give_item,dismantle_equipment,calculate_boss_attributes_full, apply_equipment_stats,generate_equipment_from_catalog, identify_equipment, format_equipment, get_random_loot_for_boss, load_set_effects, pplayer_gain_exp
from discord import ButtonStyle

intents = discord.Intents.default()
intents.message_content = True
bot = discord.Client(intents=intents)
tree = app_commands.CommandTree(bot)

players = {}
battles = {}
teams = {}
wanted_list = []

godlike_boss_active = None 
boss_active = None
ultimate_boss_active = None 

def load_fame_shop():
    with open("fameshop.json", "r", encoding="utf-8") as f:
        return json.load(f)

def load_chaos_fameshop():
    with open("chaosfameshop.json", "r", encoding="utf-8") as f:
        return json.load(f)
    
# Load skills from JSON
SKILL_FILE = "skills.json"
if os.path.exists(SKILL_FILE):
    with open(SKILL_FILE, "r", encoding="utf-8") as f:
        skills_data = json.load(f)
else:
    skills_data = {}

UNIQUE_FILE = "weapon_uniqueskill.json"

if os.path.exists(UNIQUE_FILE):
    with open(UNIQUE_FILE, "r", encoding="utf-8") as f:
        unique_skills_data = json.load(f)
else:
    unique_skills_data = {}

# Merge thêm companion skills nếu có
for comp_skill_file in ["companionskills.json", "companion_uniqueskills.json"]:
    if os.path.exists(comp_skill_file):
        with open(comp_skill_file, "r", encoding="utf-8") as f:
            skills_data.update(json.load(f))

# Load boss list
BOSS_FILE = "bosses.json"
if os.path.exists(BOSS_FILE):
    with open(BOSS_FILE, "r", encoding="utf-8") as f:
        boss_list = json.load(f)
else:
    boss_list = []

ULTIMATE_BOSS_FILE = "ultimate_bosses.json"
if os.path.exists(ULTIMATE_BOSS_FILE):
    with open(ULTIMATE_BOSS_FILE, "r", encoding="utf-8") as f:
        ultimate_boss_list = json.load(f)
else:
    ultimate_boss_list = []

PLAYER_FILE = "players.json"

def save_players():
    with open(PLAYER_FILE, "w", encoding="utf-8") as f:
        json.dump(players, f, indent=2)

def load_players():
    global players
    if os.path.exists(PLAYER_FILE):
        with open(PLAYER_FILE, "r", encoding="utf-8") as f:
            players = json.load(f)

CONFIG_FILE = "guild.json"

with open("companionpassives.json", "r", encoding="utf-8") as f:
    companion_passives = json.load(f)

# Load
if os.path.exists(CONFIG_FILE):
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        guild_configs = json.load(f)
else:
    guild_configs = {}

# Lưu
def save_config():
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(guild_configs, f, indent=2)


with open("equipments.json", "r", encoding="utf-8") as f:
    EQUIPMENT_LIBRARY = json.load(f)

with open("passives.json", "r", encoding="utf-8") as f:
    passive_skills = json.load(f)
with open("advancepassives.json", "r", encoding="utf-8") as f:
    advance_passives = json.load(f)

def load_market():
    import json
    try:
        with open("market.json", "r", encoding="utf-8") as f:
            return json.load(f)
    except:
        return []

def save_market(market):
    import json
    with open("market.json", "w", encoding="utf-8") as f:
        json.dump(market, f, indent=2, ensure_ascii=False)

def reduce_active_buffs(p):
    if not p or not p.get("active_buffs"):
        return
    
    new_buffs = []
    for buff in p["active_buffs"]:
        buff["duration"] -= 1
        if buff["duration"] > 0:
            new_buffs.append(buff)

    p["active_buffs"] = new_buffs

async def handle_skill_use(interaction, slot, player, boss=None, boss_type="normal", target_user=None):
    is_dummy = boss_type == "dummy"
    if boss and not is_dummy:
        boss_alive = boss.get("current_hp", 0) > 0
        is_battle_tower = boss.get("battle_tower", False)

        if not is_battle_tower and not is_dummy:
            if boss_type == "ultimate" and ultimate_boss_active != boss:
                await interaction.response.send_message("⚠️ Boss đã thay đổi. Hãy dùng lệnh lại.", ephemeral=True)
                return
            elif boss_type == "godlike":
                team_id = player.get("team_id")
                expected_key = f"team_{team_id}_boss"
                if expected_key not in battles or battles[expected_key]["boss"] != boss:
                    await interaction.response.send_message("⚠️ Boss đã thay đổi hoặc không còn tồn tại.", ephemeral=True)
                    return
            elif boss_type != "ultimate" and boss_active != boss:
                await interaction.response.send_message("⚠️ Boss đã thay đổi. Hãy dùng lệnh lại.", ephemeral=True)
                return

        if not boss_alive:
            await interaction.response.send_message("⚰️ Boss đã bị tiêu diệt!", ephemeral=True)
            return

    uid = str(interaction.user.id)
    show = is_battle_tower if boss and not is_dummy else False
    if player.get("hp", 0) <= 0:
        msg = f"💀 Bạn đã bị hạ gục!"
        companion_info = player.get("battle_companion")
        if companion_info:
            comp = companion_info["data"]
            if comp and comp.get("hp", calculate_companion_full_stats(comp)["max_hp"]) > 0:
                prev_hp = boss["current_hp"]
                msg += await rpgbotcompanion.companion_attack(comp, boss, player)
                dmg_by_companion = prev_hp - boss["current_hp"]
                if dmg_by_companion > 0:
                    boss.setdefault("hit_by", {})
                    boss["hit_by"][uid] = boss["hit_by"].get(uid, 0) + dmg_by_companion
                if boss["current_hp"] <= 0 and not is_dummy:
                    msg += handle_boss_defeated(boss, boss_type)
                    save_players()
                    await interaction.response.send_message(msg)
                    return
            reduce_active_buffs(comp)
            if boss and uid in boss.get("hp_by", {}) and boss["hp_by"][uid] > 0 and not is_dummy:
                active_boss_stats = [b.get("stat") for b in boss.get("active_buffs", [])]
                if "silence" not in active_boss_stats:
                    msg += boss_counter_attack(uid, boss)
            if not is_dummy:
                reduce_active_buffs(boss)
        await interaction.response.send_message(msg, delete_after=20)
        return
    active_stats = [b.get("stat") for b in player.get("active_buffs", [])]
    if "silence" in active_stats:
        msg = f"💀 Bạn đang bị câm lặng!"
        reduce_active_buffs(player)
        companion_info = player.get("battle_companion")
        if companion_info:
            comp = companion_info["data"]
            if comp and comp.get("hp", calculate_companion_full_stats(comp)["max_hp"]) > 0:
                prev_hp = boss["current_hp"]
                msg += await rpgbotcompanion.companion_attack(comp, boss, player)
                dmg_by_companion = prev_hp - boss["current_hp"]
                if dmg_by_companion > 0:
                    boss.setdefault("hit_by", {})
                    boss["hit_by"][uid] = boss["hit_by"].get(uid, 0) + dmg_by_companion
                if boss["current_hp"] <= 0 and not is_dummy:
                    msg += handle_boss_defeated(boss, boss_type)
                    save_players()
                    await interaction.response.send_message(msg)
                    return
            reduce_active_buffs(comp)
            if boss and uid in boss.get("hp_by", {}) and boss["hp_by"][uid] > 0 and not is_dummy:
                active_boss_stats = [b.get("stat") for b in boss.get("active_buffs", [])]
                if "silence" not in active_boss_stats:
                    msg += boss_counter_attack(uid, boss)
            if not is_dummy:
                reduce_active_buffs(boss)   
        return
    if not (1 <= slot <= 4):
        await interaction.response.send_message("❗ Vị trí kỹ năng phải từ 1 đến 4.", ephemeral=show)
        return

    skill_key = player.get("equipped_skills", [None]*4)[slot - 1]
    if not skill_key:
        await interaction.response.send_message("❗ Chưa trang bị kỹ năng.", ephemeral=show)
        return

    skill = skills_data.get(skill_key)
    if not skill:
        skill = unique_skills_data.get(skill_key)

    if not skill:
        await interaction.response.send_message("❗ Kỹ năng không tồn tại.", ephemeral=show)
        return

    base_stats = calculate_attributes(player)
    stats = base_stats
    msg = f"✨ **{player['name']}** dùng **{skill['name']}**:\n"

    # Kiểm tra vũ khí
    equipped_weapon = player.get("equipped_items", {}).get("weapon", {})
    weapon_id = equipped_weapon.get("item_id")
    weapon_data = EQUIPMENT_LIBRARY.get(weapon_id, {})
    current_weapon_type = weapon_data.get("weapon_type", None)
    if skill.get("weapon_type", "any") != "any" and skill["weapon_type"] != current_weapon_type:
        await interaction.response.send_message(
            f"❗ Kỹ năng yêu cầu vũ khí **{skill['weapon_type']}**, bạn đang dùng **{current_weapon_type or 'không rõ'}**.",
            ephemeral=show
        )
        return
    if skill["weapon_type"] == "revolver":
        ammo = player.get("c_ammo", 0)
        if ammo < 1:
            await interaction.response.send_message("❗ Không còn đạn.", ephemeral=show)
            return
        player["c_ammo"] = ammo - 1

    # Hỗ trợ (buff/heal)
    if skill["type"] == "support":
        if skill.get("aoe") and player.get("team_id"):
            team_id = player["team_id"]
            team_members = [p for p in players.values() if p.get("team_id") == team_id and p.get("hp", 0) > 0]
        else:
            team_members = [player if not skill.get("has_target") or not target_user else players.get(str(target_user.id))]

        faith = stats.get("faith", 0) if player.get("class") in ("cleric", "paladin") else 0
        if player["mana"] < skill["mana_cost"]:
            await interaction.response.send_message("❗ Không đủ mana.", ephemeral=show)
            return
        player["mana"] -= skill["mana_cost"]

        total_buff_msgs = []
        for member in team_members:
            if not member:
                continue
            target_stats = calculate_attributes(member)
            member.setdefault("active_buffs", [])
            buff_msgs = []

            for buff in skill.get("support", []):
                stat = buff["stat"]
                orig_amt = buff["amount"]
                amt = orig_amt * (1 + faith * 0.0001)
                is_percent = buff.get("is_percent", False)
                duration = buff.get("duration", 1)

                if stat == "revive":
                    if member.get("hp", 0) > 0:
                        buff_msgs.append(f"⚠️ {member['name']} đang sống, không thể hồi sinh!")
                    else:
                        revived = 1000
                        member["hp"] = revived
                        if boss:
                            boss["hp_by"][str(member["uid"])] = revived
                        buff_msgs.append(f"✨ {member['name']} hồi sinh với {revived} HP!")
                    continue
                if member.get("hp", 0) <= 0:
                    buff_msgs.append(f"💀 {member['name']} đã gục, không nhận hiệu ứng **{stat}**.")
                    continue

                if stat == "hp":
                    healed = int(target_stats["max_hp"] * amt / 100) if is_percent else amt
                    member["hp"] = min(target_stats["max_hp"], member.get("hp", target_stats["max_hp"]) + healed)
                    buff_msgs.append(f"💚 Hồi {healed} HP")
                    if boss and member == player and uid in boss.get("hp_by", {}):
                        boss["hp_by"][uid] = member["hp"]
                elif stat == "mana":
                    recovered = int(target_stats["mana"] * amt / 100) if is_percent else amt
                    member["mana"] = min(target_stats["mana"], member.get("mana", target_stats["mana"]) + recovered)
                    buff_msgs.append(f"🔋 Hồi {recovered} mana")
                elif stat == "stamina":
                    recovered = int(target_stats["stamina"] * amt / 100) if is_percent else amt
                    member["stamina"] = min(target_stats["stamina"], member.get("stamina", target_stats["stamina"]) + recovered)
                    buff_msgs.append(f"🔋 Hồi {recovered} thể lực")
                elif stat == "ammo_refill":
                    member["c_ammo"] = 6
                    buff_msgs.append(f"🔫 Nạp đầy 6 đạn")
                else:
                    buff_data = {"stat": stat, "amount": amt, "is_percent": is_percent, "duration": duration+1}
                    member["active_buffs"].append(buff_data.copy())
                    label = EFFECT_LABELS_VI.get(stat, stat)
                    buff_msgs.append(f"{label}+{amt}{'%' if is_percent else ''} ({duration} lượt)")

                    companion_info = member.get("battle_companion")
                    if companion_info:
                        companion = companion_info.get("data")
                        if companion and companion.get("hp", calculate_companion_full_stats(companion)["max_hp"]) > 0:
                            companion.setdefault("active_buffs", []).append(buff_data.copy())
                            buff_msgs.append(f"🐾 Companion **{companion.get('name', '???')}** nhận {label}")

            if buff_msgs:
                total_buff_msgs.append(f"🔹 **{member['name']}**: {', '.join(buff_msgs)}")

        if player.get("class") in ("cleric", "paladin") and len(team_members) > 1 and not is_dummy:
            player["bonus_faith"] = player.get("bonus_faith", 0) + 10

        msg += f"✨ Hiệu ứng:\n" + "\n".join(total_buff_msgs)

        # Khôi phục stamina và mana mỗi lượt
        player["stamina"] = min(base_stats["stamina"], player.get("stamina", base_stats["stamina"]) + 50 + stats.get("stamina_regen", 0))
        player["mana"] = min(base_stats["mana"], player.get("mana", base_stats["mana"]) + stats.get("mana_regen", 0))
        player["hp"] = min(base_stats["max_hp"], player.get("hp", base_stats["max_hp"]) + stats.get("hp_regen", 0))
        reduce_active_buffs(player)

        # Giảm độ bền vũ khí
        if "weapon" in player.get("equipped_items", {}):
            player["equipped_items"]["weapon"]["durability"] = max(
                0,
                player["equipped_items"]["weapon"].get("durability", 100) - 2
            )
            if player["equipped_items"]["weapon"]["durability"] <= 50:
                msg += f"\n⚠️ Vũ khí sắp hỏng! ({player['equipped_items']['weapon']['durability']} độ bền)"

        await interaction.response.send_message(msg, delete_after=20)
        return

    # Tấn công
    if skill["type"] == "phys" and player["stamina"] < skill["stamina_cost"]:
        await interaction.response.send_message("❗ Không đủ thể lực.", ephemeral=show)
        return
    if skill["type"] == "magic" and player["mana"] < skill["mana_cost"]:
        await interaction.response.send_message("❗ Không đủ mana.", ephemeral=show)
        return
    if skill["type"] == "true" and player["mana"] < skill["mana_cost"]:
        await interaction.response.send_message("❗ Không đủ mana.", ephemeral=show)
        return
    if skill["type"] == "phys":
        player["stamina"] -= skill["stamina_cost"]
    elif skill["type"] == "true":
        player["mana"] -= skill["mana_cost"]
    else:player["mana"] -= skill["mana_cost"]

    buff_msgs = []
    if "support" in skill:
        player.setdefault("active_buffs", [])
        for buff in skill["support"]:
            stat = buff["stat"]
            amt = buff["amount"]
            is_percent = buff.get("is_percent", False)
            duration = buff.get("duration", 1)
            if stat == "hp":
                healed = int(stats["max_hp"] * amt / 100) if is_percent else amt
                player["hp"] = min(stats["max_hp"], player.get("hp", stats["max_hp"]) + healed)
                buff_msgs.append(f"💚 Hồi {healed} HP")
                if boss and uid in boss.get("hp_by", {}):
                    boss["hp_by"][uid] = player["hp"]
            elif stat == "mana":
                recovered = int(stats["mana"] * amt / 100) if is_percent else amt
                player["mana"] = min(stats["mana"], player.get("mana", stats["mana"]) + recovered)
                buff_msgs.append(f"🔋 Hồi {recovered} mana")
            else:
                player["active_buffs"].append({"stat": stat, "amount": amt, "is_percent": is_percent, "duration": duration+1})
                label = EFFECT_LABELS_VI.get(stat, stat)
                buff_msgs.append(f"{label}+{amt}{'%' if is_percent else ''} ({duration} lượt)")
        base_stats = calculate_attributes(player)
        stats = base_stats

    attack_times = int(stats.get("attack_count", 1))
    total_dmg = 0
    crit_count = 0
    hit_count = 0
    boss_stats = calculate_boss_attributes_full(boss)
    base_acc = stats.get("accuracy", 100)
    boss_eva = boss_stats.get("evasion", 0)

    for i in range(attack_times):
        hit_chance = base_acc / (base_acc + boss_eva) if base_acc + boss_eva > 0 else 1.0
        if random.random() > hit_chance:
            boss_eva *= 0.9
            continue
        hit_count += 1
        is_crit = False
        if (skill["type"] == "phys"):
            is_crit = random.random() < stats.get("crit_rate", 0) / 100
        if is_crit:
            crit_count += 1
        if (skill["type"] != "true"):
            base_dmg = stats["phys_atk" if skill["type"] == "phys" else "magic_atk"] * skill["scale"] * (stats.get("weapon_damage", 0) / 100)
        else: base_dmg = stats["faith"] * skill["scale"] * (stats.get("weapon_damage", 0) / 100)
        dmg = int(base_dmg * (stats.get("crit_dmg", 1.5) if is_crit else 1))
        total_dmg += dmg
    if (skill["type"] != "true"):
        reduction = calculate_damage_reduction(
            boss_stats["phys_def" if skill["type"] == "phys" else "magic_def"],
            stats.get("phys_pen" if skill["type"] == "phys" else "magic_pen", 0)
        )
        final_dmg = min(boss["current_hp"], int(total_dmg * (1 - reduction)))
    else:
        final_dmg = min(boss["current_hp"], int(total_dmg))
    barrier = boss.get("magic_barrier", 0)
    if barrier > 0:
        if final_dmg <= barrier:
            boss["magic_barrier"] -= final_dmg
            buff_msgs.append(f"🛡️ Khiên phép hấp thụ hết ({boss['magic_barrier']} còn)")
            final_dmg = 0
        else:
            boss["magic_barrier"] = 0
            final_dmg -= barrier
            buff_msgs.append("🛡️ Khiên phép bị phá!")

    boss["current_hp"] -= final_dmg
    boss.setdefault("hit_by", {})[uid] = boss["hit_by"].get(uid, 0) + final_dmg
    boss["last_hit_by"] = uid
    boss.setdefault("hp_by", {})[uid] = base_stats["max_hp"]

    lifesteal = int(final_dmg * stats.get("lifesteal_percent", 0) / 100)
    manasteal = int(final_dmg * stats.get("manasteal_percent", 0) / 100)
    if lifesteal > 100:
        buff_msgs.append(f"❤️ Hút {lifesteal} HP")
    if manasteal > 100:
        buff_msgs.append(f"💠 Hút {manasteal} mana")
    player["hp"] = min(base_stats["max_hp"], player.get("hp", base_stats["max_hp"]) + lifesteal)
    player["mana"] = min(base_stats["mana"], player.get("mana", base_stats["mana"]) + manasteal)

    if final_dmg > 0:
        msg += f"🗡️ Tấn công ({hit_count}/{attack_times} trúng, {crit_count} chí mạng): {final_dmg} sát thương!\n"
    if buff_msgs:
        msg += f"✨ Hiệu ứng: {', '.join(buff_msgs)}\n"

    debuff_msgs = []
    if "debuff" in skill:
        boss.setdefault("active_buffs", [])
        for debuff in skill["debuff"]:
            effect_res = boss_stats.get("effect_res", 1)
            effect_pierce = stats.get("effect_pierce", 0)
            chance = (effect_res * (1 - (effect_pierce * 0.001))) / 100
            if random.random() < chance:
                debuff_msgs.append(f"🛡️ Kháng **{EFFECT_LABELS_VI.get(debuff['stat'], debuff['stat'])}**")
                continue
            boss["active_buffs"].append({
                "stat": debuff["stat"],
                "amount": debuff["amount"],
                "is_percent": debuff.get("is_percent", False),
                "duration": debuff.get("duration", 1),
                "source_uid": uid
            })
            label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
            debuff_msgs.append(f"{label}{debuff['amount']} ({debuff['duration']} lượt)")
        if debuff_msgs:
            msg += f"🧪 Debuff: {', '.join(debuff_msgs)}\n"

    if boss and "active_buffs" in boss:
        total_hp_loss = 0
        for buff in boss["active_buffs"]:
            if buff["stat"] == "hp":
                amt = buff["amount"]
                is_percent = buff.get("is_percent", False)
                source_uid = buff.get("source_uid")
                sen_limit = -999999 if not source_uid or source_uid not in players else calculate_attributes(players[source_uid]).get("damage_overtime", 250)
                hp_loss = max(int(boss_stats["max_hp"] * amt / 100) if is_percent else int(amt), -sen_limit)
                total_hp_loss += hp_loss
                if source_uid:
                    boss["hit_by"][source_uid] = boss["hit_by"].get(source_uid, 0) + hp_loss
        if total_hp_loss < 0:
            boss["current_hp"] += total_hp_loss
            msg += f"☠️ Mất {abs(total_hp_loss)} HP từ debuff!\n"
    if boss["current_hp"] <= 0:
        if not is_dummy:
            msg += handle_boss_defeated(boss, boss_type)
            save_players()
        await interaction.response.send_message(msg, delete_after=20)
        return

    companion_info = player.get("battle_companion")
    if companion_info:
        comp = companion_info["data"]
        if comp and comp.get("hp", calculate_companion_full_stats(comp)["max_hp"]) > 0:
            prev_hp = boss["current_hp"]
            msg += await rpgbotcompanion.companion_attack(comp, boss, player)
            dmg_by_companion = prev_hp - boss["current_hp"]
            if dmg_by_companion > 0:
                boss["hit_by"][uid] = boss["hit_by"].get(uid, 0) + dmg_by_companion
            if boss["current_hp"] <= 0 and not is_dummy:
                msg += handle_boss_defeated(boss, boss_type)
                save_players()
                await interaction.response.send_message(msg, delete_after=20)
                return

    if not is_dummy:
        active_boss_stats = [b.get("stat") for b in boss.get("active_buffs", [])]
        if "silence" not in active_boss_stats:
            msg += boss_counter_attack(uid, boss)
    if player.get("hp", 0) <= 0 and boss.get("battle_tower", False):
        msg += f"\n💀 Bạn bị đánh bại!\n📉 Tầng thử thách giảm xuống {max(1, player.get('challenge_level', 1) - 10)}."
        player["highest_challenge_level"] = max(player.get("highest_challenge_level", 1), player.get("challenge_level", 1))
        if "battle_tower_boss" in player:
            del player["battle_tower_boss"]
        save_players()
        await interaction.response.send_message(msg, delete_after=20)
        return

    player["stamina"] = min(base_stats["stamina"], player.get("stamina", base_stats["stamina"]) + 50 + stats.get("stamina_regen", 0))
    player["mana"] = min(base_stats["mana"], player.get("mana", base_stats["mana"]) + stats.get("mana_regen", 0))
    player["hp"] = min(base_stats["max_hp"], player.get("hp", base_stats["max_hp"]) + stats.get("hp_regen", 0))
    reduce_active_buffs(player)
    if companion_info:
        reduce_active_buffs(comp)
    if not is_dummy:
        reduce_active_buffs(boss)
    # Giảm độ bền vũ khí
    if "weapon" in player.get("equipped_items", {}):
        player["equipped_items"]["weapon"]["durability"] = max(
            0,
            player["equipped_items"]["weapon"].get("durability", 100) - 2
        )
        if player["equipped_items"]["weapon"]["durability"] <= 50:
            msg += f"⚠️ Vũ khí sắp hỏng! ({player['equipped_items']['weapon']['durability']} độ bền)\n"

    await interaction.response.send_message(msg, delete_after=20)

def boss_counter_attack(uid, boss_obj):
    if not boss_obj or boss_obj["current_hp"] <= 0:
        return ""

    alive_targets = []
    for uid in boss_obj.get("hp_by", {}):
        player_data = players.get(uid)
        if not player_data or boss_obj["hp_by"].get(uid, 0) <= 0:
            continue
        alive_targets.append((uid, "player"))
        companion_info = player_data.get("battle_companion", {})
        comp = companion_info.get("data")
        if comp and comp.get("hp", calculate_companion_full_stats(comp)["max_hp"]) > 0:
            alive_targets.append((uid, "companion"))

    if not alive_targets:
        return ""

    weights = []
    for uid, target_type in alive_targets:
        aggro = calculate_attributes(players[uid]).get("aggro", 100) if target_type == "player" else \
                calculate_companion_full_stats(players[uid].get("battle_companion", {}).get("data")).get("aggro", 100)
        weights.append(aggro)
    if not weights or sum(weights) == 0:
        return ""

    victim_uid, target_type = random.choices(alive_targets, weights=weights, k=1)[0]
    victim_data = players[victim_uid]
    msg = f"☠️ **{boss_obj['name']}** phản công:\n"

    boss_stats = calculate_boss_attributes_full(boss_obj)
    atk_type = boss_obj.get("atk_type", "physical")
    boss_atk = boss_stats["phys_atk" if atk_type == "physical" else "magic_atk"]
    boss_accuracy = boss_stats.get("accuracy", 100)
    dmg = random.randint(int(boss_atk * 0.8), int(boss_atk * 1.2))
    crit_count = 0
    if atk_type == "physical" and random.random() < boss_stats.get("crit_rate", 0) / 100:
        dmg = int(dmg * (boss_stats.get("crit_dmg", 1.5) / 100))
        crit_count = 1

    if target_type == "player":
        stats = calculate_attributes(victim_data)
        evasion = stats.get("evasion", 0)
        hit_chance = boss_accuracy / (boss_accuracy + evasion)
        if random.random() > hit_chance:
            msg += f"🌀 **{victim_data['name']}** né tránh!"
            if victim_data.get("class") == "dancer":
                max_stamina = stats.get("stamina", 100)
                victim_data["stamina"] = min(max_stamina, victim_data.get("stamina", max_stamina) + 160)
                msg += f" 💃 Hồi 160 thể lực!"
            return msg

        if atk_type == "physical" and any(buff.get("stat") == "physical_immune" for buff in victim_data.get("active_buffs", [])):
            msg += f"🛡️ **{victim_data['name']}** miễn nhiễm vật lý!"
            return msg
        if atk_type == "magic" and any(buff.get("stat") == "magical_immune" for buff in victim_data.get("active_buffs", [])):
            msg += f"🛡️ **{victim_data['name']}** miễn nhiễm phép!"
            return msg

        defense = stats.get("phys_def" if atk_type == "physical" else "magic_def", 0)
        penetration = boss_stats.get("phys_pen" if atk_type == "physical" else "magic_pen", 0)
        reduction = calculate_damage_reduction(defense, penetration)
        reduced_dmg = int(dmg * (1 - reduction))
        magic_barrier = stats.get("magic_barrier", 0)
        mana = victim_data.get("mana", 0)
        absorbable = min(reduced_dmg, magic_barrier, mana)
        victim_data["mana"] = max(0, mana - absorbable)
        hp_loss = max(0, reduced_dmg - absorbable)
        victim_data["hp"] = max(0, victim_data.get("hp", stats["max_hp"]) - hp_loss)
        # Giảm 5 độ bền của các trang bị còn lại (trừ vũ khí)
        for slot, item in victim_data.get("equipped_items", {}).items():
            if slot == "weapon":
                continue
            if not item or item.get("type") != "equip":
                continue
            if "durability" in item:
                item["durability"] = max(0, item["durability"] - 5)
            else: item["durability"] = 300
            if item["durability"] <= 50:
                msg += f"⚠️ Trang bị ở ô `{slot}` sắp hỏng! ({item['durability']} độ bền)\n"


        boss_obj["hp_by"][victim_uid] = max(0, boss_obj["hp_by"][victim_uid] - hp_loss)

        msg += f"🗡️ ({1 if hp_loss > 0 else 0}/1 trúng, {crit_count} chí mạng): {hp_loss} sát thương lên **{victim_data['name']}**!\n"
        if absorbable > 0:
            msg += f"🛡️ Khiên phép chặn {absorbable}\n"

        lifesteal = int(hp_loss * boss_stats.get("lifesteal_percent", 0) / 100)
        if lifesteal > 100:
            msg += f"🩸 Hút {lifesteal} HP\n"
        boss_obj["current_hp"] = min(boss_stats["max_hp"], boss_obj["current_hp"] + lifesteal)

        debuff_msgs = []
        for debuff in boss_obj.get("debuffs", []):
            if random.random() <= boss_stats.get("effect_hit", 100) / (boss_stats.get("effect_hit", 100) + stats.get("effect_res", 0) + 1):
                victim_data.setdefault("active_buffs", []).append({
                    "stat": debuff["stat"],
                    "amount": debuff["amount"],
                    "duration": debuff.get("duration", 2)
                })
                label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
                debuff_msgs.append(f"{label}{debuff['amount']} ({debuff['duration']} lượt)")
        if debuff_msgs:
            msg += f"🧪 Debuff: {', '.join(debuff_msgs)}\n"

        if hp_loss > 0:
            boss_obj.setdefault("damage_to_players", {})[victim_uid] = boss_obj.get("damage_to_players", {}).get(victim_uid, 0) + hp_loss
        if victim_data["hp"] <= 0:
            msg += f"💀 **{victim_data['name']}** bị hạ gục!\n"
        # Kiểm tra buff hồi sinh
        resurrect_buff = next((buff for buff in victim_data.get("active_buffs", []) if buff.get("stat") == "resurrect"), None)
        if resurrect_buff:
            victim_data["hp"] = 1000
            victim_data["active_buffs"].remove(resurrect_buff)
            msg += f"✨ **{victim_data['name']}** hồi sinh từ cõi chết với 1000 HP!\n"

        if boss_obj["hp_by"][victim_uid] > 0:
            counter_dmg = max(0, stats.get("counter", 0) - boss_stats.get("counter_resist", 0))
            if counter_dmg > 0:
                absorbable = min(counter_dmg, boss_stats.get("magic_barrier", 0), boss_obj.get("mana", 0))
                boss_obj["mana"] = max(0, boss_obj.get("mana", 0) - absorbable)
                hp_loss = int(max(0, counter_dmg - absorbable) * (1 - calculate_damage_reduction(boss_stats.get("phys_def", 0), stats.get("phys_pen", 0))))
                boss_obj["current_hp"] -= hp_loss
                msg += f"🔁 Phản kích: {hp_loss} sát thương!\n"
                if boss_obj["current_hp"] <= 0:
                    msg += handle_boss_defeated(boss_obj, "ultimate" if boss_obj == ultimate_boss_active else "normal")
    else:
        comp = victim_data.get("battle_companion", {}).get("data")
        stats = calculate_companion_full_stats(comp)
        evasion = stats.get("evasion", 0)
        hit_chance = boss_accuracy / (boss_accuracy + evasion)
        if random.random() > hit_chance:
            msg += f"🌀 Đồng hành **{comp['name']}** né tránh!\n"
            return msg

        if atk_type == "physical" and any(buff.get("stat") == "physical_immune" for buff in comp.get("active_buffs", [])):
            msg += f"🛡️ Đồng hành **{comp['name']}** miễn nhiễm vật lý!\n"
            return msg
        if atk_type == "magic" and any(buff.get("stat") == "magical_immune" for buff in comp.get("active_buffs", [])):
            msg += f"🛡️ Đồng hành **{comp['name']}** miễn nhiễm phép!\n"
            return msg

        defense = stats.get("phys_def" if atk_type == "physical" else "magic_def", 0)
        penetration = boss_stats.get("phys_pen" if atk_type == "physical" else "magic_pen", 0)
        reduction = calculate_damage_reduction(defense, penetration)
        reduced_dmg = int(dmg * (1 - reduction))
        magic_barrier = stats.get("magic_barrier", 0)
        mana = comp.get("mana", 0)
        absorbable = min(reduced_dmg, magic_barrier, mana)
        comp["mana"] = max(0, mana - absorbable)
        hp_loss = max(0, reduced_dmg - absorbable)
        comp["hp"] = max(0, comp.get("hp", stats["max_hp"]) - hp_loss)

        msg += f"🗡️ ({1 if hp_loss > 0 else 0}/1 trúng, {crit_count} chí mạng): {hp_loss} sát thương lên đồng hành **{comp['name']}**!\n"
        if absorbable > 0:
            msg += f"🛡️ Khiên phép chặn {absorbable}\n"

        lifesteal = int(hp_loss * boss_stats.get("lifesteal_percent", 0) / 100)
        if lifesteal > 100:
            msg += f"🩸 Hút {lifesteal} HP\n"
        boss_obj["current_hp"] = min(boss_stats["max_hp"], boss_obj["current_hp"] + lifesteal)

        debuff_msgs = []
        for debuff in boss_obj.get("debuffs", []):
            if random.random() <= boss_stats.get("effect_hit", 100) / (boss_stats.get("effect_hit", 100) + stats.get("effect_res", 0) + 1):
                comp.setdefault("active_buffs", []).append({
                    "stat": debuff["stat"],
                    "amount": debuff["amount"],
                    "duration": debuff.get("duration", 2)
                })
                label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
                debuff_msgs.append(f"{label}{debuff['amount']} ({debuff['duration']} lượt)")
        if debuff_msgs:
            msg += f"🧪 Debuff: {', '.join(debuff_msgs)}\n"

        if comp["hp"] <= 0:
            msg += f"💀 Đồng hành **{comp['name']}** bị hạ gục!\n"
        # Kiểm tra buff hồi sinh cho đồng hành
        resurrect_buff = next((buff for buff in comp.get("active_buffs", []) if buff.get("stat") == "resurrect"), None)
        if resurrect_buff:
            comp["hp"] = 1000
            comp["active_buffs"].remove(resurrect_buff)
            msg += f"✨ Đồng hành **{comp['name']}** hồi sinh từ cõi chết với 1000 HP!\n"

    return msg

def handle_boss_defeated(boss_obj, boss_type):
    global boss_active, ultimate_boss_active, players
    if boss_type == "dummy": return
    msg = f"🏆 **{boss_obj['name']}** bị tiêu diệt!\n"

    killer = boss_obj.get("last_hit_by")
    if killer and killer in players:
        msg += f"💥 **{players[killer]['name']}** kết liễu!\n"

    if not boss_obj.get("battle_tower"):
        for wanted in wanted_list:
            if wanted["id"] == boss_obj.get("id"):
                players[killer]["gold"] += wanted["gold"]
                players[killer]["gem"] += wanted["gem"]
                players[killer]["bounty"] = players[killer].get("bounty", 0) + 1
                msg += f"🏅 **{players[killer]['name']}** nhận {wanted['gold']} vàng, {wanted['gem']} 💎, Bounty +1\n"
                wanted_list.remove(wanted)
                break

    total_dmg = sum(boss_obj.get("hit_by", {}).values())
    reward_xp = min(boss_obj["xp"], 50000)
    reward_gold = boss_obj["gold"]
    reward_gem = boss_obj.get("gem", 0)

    for pid, dmg in boss_obj.get("hit_by", {}).items():
        if dmg <= 0 or pid not in players:
            continue
        p = players[pid]
        player_stats = calculate_attributes(p)
        ratio = dmg / total_dmg if total_dmg > 0 else 1
        if boss_type == "godlike":
            ratio = 1
        gain_xp = int(reward_xp * ratio * (1 + player_stats.get("xp_bonus", 0) / 100))
        gain_gold = int(reward_gold * ratio * (1 + player_stats.get("gold_bonus", 0) / 100))
        gain_gem = int(reward_gem * ratio)

        if boss_obj.get("battle_tower"):
            current_floor = boss_obj.get("floor")
            p["challenge_level"] = current_floor + 1
            p["highest_challenge_level"] = max(p.get("highest_challenge_level", 1), p["challenge_level"])
            if current_floor < p["highest_challenge_level"] - 1 or current_floor > 300:
                gain_xp = gain_gold = gain_gem = 0
            if "battle_tower_boss" in p:
                del p["battle_tower_boss"]
            msg += f"📈 **{p['name']}** lên tầng {p['challenge_level']}!\n"
        else:
            loot, loot_msg = get_random_loot_for_boss(boss_obj, uid=pid, player_stats=player_stats, players=players)
            if loot or loot_msg != "Không có vật phẩm":
                p.setdefault("inventory", []).extend(loot)
                msg += f"🎁 **{p['name']}** nhận: {loot_msg}\n"
            if p.get("class") in ("cleric", "paladin"):
                p["bonus_faith"] = p.get("bonus_faith", 0) + 10


        if gain_xp > 0:
            if p["level"] < 300:
                p["xp"] += gain_xp
                while p["xp"] >= calculate_attributes(p)["xp_required"]:
                    p["xp"] -= calculate_attributes(p)["xp_required"]
                    p["level"] += 1
                    p["unspent_points"] = p.get("unspent_points", 0) + 3
                    msg += f"⬆️ **{p['name']}** lên cấp {p['level']}!\n"
            else:
                p["potential_xp"] = p.get("potential_xp", 0) + gain_xp
                while p.get("potential_xp", 0) >= p.get("potential_xp_required", 500 + p.get("potential_level", 0) * 300):
                    p["potential_xp"] -= p.get("potential_xp_required", 500 + p.get("potential_level", 0) * 300)
                    p["potential_level"] = p.get("potential_level", 0) + 1
                    msg += f"🌟 **{p['name']}** lên cấp tiềm năng {p['potential_level']}!\n"
        if gain_gold > 0:
            p["gold"] += gain_gold
        if gain_gem > 0:
            p["gem"] += gain_gem
        if gain_xp > 0 or gain_gold > 0 or gain_gem > 0:
            rewards = [f"{gain_xp} XP" if gain_xp > 0 else "", f"{gain_gold} vàng" if gain_gold > 0 else "", f"{gain_gem} 💎" if gain_gem > 0 else ""]
            msg += f"🎉 **{p['name']}** nhận {', '.join(filter(None, rewards))}!\n"

        companion_info = p.get("battle_companion")
        if companion_info:
            comp = companion_info["data"]
            msg += give_companion_exp(comp, gain_xp)


    damage_to_players = boss_obj.get("damage_to_players", {})
    if damage_to_players:
        tank_id = max(damage_to_players, key=damage_to_players.get)
        if tank_id in players:
            tank_player = players[tank_id]
            bonus_gold = int(damage_to_players[tank_id] * 0.5)
            tank_player["gold"] += bonus_gold
            msg += f"🛡️ **{tank_player['name']}** chịu nhiều sát thương nhất, nhận {bonus_gold} vàng!\n"

    if boss_type == "ultimate":
        ultimate_boss_active = None
    elif boss_type == "godlike":
        team_id = boss_obj.get("team_id")
        if team_id and f"team_{team_id}_boss" in battles:
            del battles[f"team_{team_id}_boss"]
    else:
        boss_active = None
    return msg

def create_player(user: discord.User):
    stats = {
        "name": user.display_name,
        "str": 5,
        "dex": 5,
        "int": 5,
        "vit": 5,
        "lck": 5,
        "sen": 5,
        "level": 1,
        "xp": 0,
        "gold": 0,
        "gem": 0,
        "potential_level": 0,
        "potential_xp": 0,
        "potential_xp_required": 500,
        "equipped_skills": ["power_strike", "fireball", "heal", None],
        "inventory": [],
        "battle_companion": {},
        "companions": [],
        "challenge_level": 1,
        "mana": 25,
        "stamina": 60,
        "hp": 150,  # sẽ cập nhật lại sau khi tính từ chỉ số
        "class": "unemployed",  # Mặc định
        "class_changed": False,
    }
    attr = calculate_attributes(stats)
    stats["hp"] = attr["max_hp"]  # gán hp đầy ngay khi tạo
    return stats

@tree.command(name="register", description="Tạo nhân vật mới")
async def register(interaction: discord.Interaction):
    load_players()  # đảm bảo dữ liệu được nạp
    uid = str(interaction.user.id)
    if uid in players:
        await interaction.response.send_message("❗ Bạn đã có nhân vật.")
        return
    players[uid] = create_player(interaction.user)
    save_players()
    await interaction.response.send_message(f"✅ Đã tạo nhân vật cho {interaction.user.display_name}!")

@tree.command(name="chooseclass", description="Chọn hoặc đổi class nhân vật")
@app_commands.describe(class_name="Tên class muốn chọn (mage, warrior, rogue, paladin, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter, cleric)")
async def chooseclass(interaction: discord.Interaction, class_name: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    class_name = class_name.lower()
    valid_classes = {
        "mage": "int",
        "warrior": "str",
        "rogue": "dex",
        "paladin": "vit",
        "pathfinder": "lck",
        "oracle": "sen",
        "archer": "dex",
        "wuxia": "str",
        "xianxia": "sen",
        "jiangwu": "str",
        "dancer": "dex",
        "hunter": "dex",
        "cleric": "sen"
    }

    weapon_map = {
        "warrior": "sword",
        "paladin": "shield",
        "mage": "staff",
        "rogue": "dagger",
        "pathfinder": "dagger",
        "oracle": "book",
        "archer": "bow",
        "wuxia": "blade",
        "xianxia": "staff",
        "jiangwu": "spear",
        "dancer": "chakram",
        "hunter": "revolver",
        "cleric": "pendant"
    }

    if class_name not in valid_classes:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: mage, warrior, rogue, paladin, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter, cleric", ephemeral=True)
        return

    p = players[uid]
    if p.get("class") == class_name:
        await interaction.response.send_message("⚠️ Bạn đã ở class này rồi.", ephemeral=True)
        return

    if p.get("class_changed", False):
        if p["gold"] < 1000000:
            await interaction.response.send_message("❌ Bạn không đủ 1,000,000 vàng để đổi class.", ephemeral=True)
            return
        p["gold"] -= 1000000
        msg = f"🔁 Đã đổi class thành **{class_name.upper()}** với giá 1,000,000 vàng!"

        # Xóa kỹ năng bị động đã học và hoàn lại vàng
        if "passive_skills" in p and isinstance(p["passive_skills"], dict):
            num_passives = len(p["passive_skills"])
            p["passive_skills"].clear()
            p["gold"] += num_passives * 10000
            msg += f"\n⚠️ Đã xóa {num_passives} kỹ năng bị động và nhận lại 💰 {num_passives * 10000} vàng."

    else:
        p["class_changed"] = True
        msg = f"✅ Đã chọn class đầu tiên: **{class_name.upper()}** (miễn phí)."

    # Cập nhật class
    p["class"] = class_name

    # Tặng vũ khí khởi đầu
    weapon_id = weapon_map[class_name]
    starter_weapon = {
        "type": "equip",
        "item_id": weapon_id,
        "rarity": "uncommon",
        "power": 2,
        "identify_count": 1,
        "unlocked": True,
        "level": 0,
        "bonus": {
            "str": 10,
            "dex": 10,
            "int": 10,
            "vit": 10,
            "lck": 10,
            "sen": 10
        }
    }
    p.setdefault("inventory", []).append(starter_weapon)
    msg += f"\n🎁 Nhận vũ khí khởi đầu: `{weapon_id}` (Uncommon, +10 tất cả chỉ số)."

    save_players()
    await interaction.response.send_message(msg, ephemeral=True)


def get_slot_for_item(item):
    item_id = item.get("item_id")
    info = EQUIPMENT_LIBRARY.get(item_id, {})
    return info.get("slot", None)

@tree.command(name="equip", description="Trang bị một món đồ vào ô tương ứng")
@app_commands.describe(index="Vị trí trong kho (số thứ tự)")
async def equip(interaction: discord.Interaction, index: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    inv = players[uid].get("inventory", [])
    if not (0 <= index < len(inv)):
        await interaction.response.send_message("❗ Vị trí không hợp lệ.", ephemeral=True)
        return

    item = inv[index]

    # Lấy slot từ catalog
    slot = get_slot_for_item(item)
    if not slot:
        await interaction.response.send_message("❗ Không xác định được slot trang bị.", ephemeral=True)
        return

    equipped = players[uid].setdefault("equipped_items", {})

    # Xử lý đặc biệt cho nhẫn (ring1 → ring4)
    if slot == "ring":
        for i in range(1, 5):
            ring_slot = f"ring{i}"
            if ring_slot not in equipped:
                item["unlocked"] = False  # 🔒 Khóa nhẫn khi đeo
                equipped[ring_slot] = item
                del inv[index]
                save_players()
                await interaction.response.send_message(f"💍 Đã trang bị vào **{ring_slot}**.")
                return
        await interaction.response.send_message("❗ Bạn đã đeo đủ 4 nhẫn. Hãy gỡ một cái ra trước.", ephemeral=True)
        return
    # Nếu có vũ khí mới và có unique_skill_id thì thêm vào owned_skills
    if slot == "weapon":
        weapon_id = item["item_id"]
        weapon_data = EQUIPMENT_LIBRARY.get(weapon_id)
        if weapon_data and "unique_skill_id" in weapon_data:
            skill_id = weapon_data["unique_skill_id"]
            if skill_id not in players[uid].setdefault("owned_skills", []):
                players[uid]["owned_skills"].append(skill_id)

    # Trang bị thông thường (armor, glove, weapon, ...)
    previous = equipped.get(slot)
    equipped[slot] = item
    del inv[index]

    msg = f"✅ Đã trang bị `{item['item_id']}` vào ô **{slot}**."
    if previous:
        previous_id = previous["item_id"]
        prev_data = EQUIPMENT_LIBRARY.get(previous_id)
        if prev_data and "unique_skill_id" in prev_data:
            skill_id = prev_data["unique_skill_id"]
            if skill_id in players[uid]["owned_skills"]:
                players[uid]["owned_skills"].remove(skill_id)
        inv.append(previous)
        msg += f"\n🔁 Trang bị cũ đã chuyển về kho."
    players[uid]["stats"] = calculate_attributes(players[uid])
    save_players()
    await interaction.response.send_message(msg, ephemeral=True)


@tree.command(name="unequip", description="Gỡ một món đồ và đưa vào kho")
@app_commands.describe(slot="Loại trang bị muốn gỡ (weapon, armor, helmet, glove, boots)")
async def unequip(interaction: discord.Interaction, slot: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    eq = players[uid].get("equipped_items", {})
    item = eq.pop(slot, None)
    if slot == "weapon":
        weapon_id = item["item_id"]
        weapon_data = EQUIPMENT_LIBRARY.get(weapon_id)
        if weapon_data and "unique_skill_id" in weapon_data:
            skill_id = weapon_data["unique_skill_id"]
            if skill_id in players[uid].get("owned_skills", []):
                players[uid]["owned_skills"].remove(skill_id)
    if not item:
        await interaction.response.send_message("❗ Không có trang bị nào trong ô này.", ephemeral=True)
        return

    players[uid].setdefault("inventory", []).append(item)
    players[uid]["stats"] = calculate_attributes(players[uid])
    save_players()
    await interaction.response.send_message(f"✅ Đã gỡ trang bị `{slot}` và đưa vào kho.")


@tree.command(name="rest", description="Nghỉ ngơi và hồi đầy máu, mana, stamina nếu không trong combat")
async def rest(interaction: discord.Interaction):
    uid = str(interaction.user.id)

    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    player = players[uid]
    
    # Kiểm tra nếu đang trong khiêu chiến (Hero Challenge hoặc Hỗn Chiến)
    if player.get("challenge_state", {}).get("active", False):
        await interaction.response.send_message("⚔️ Bạn đang trong khiêu chiến anh hùng, không thể nghỉ ngơi!", ephemeral=True)
        return

    # Kiểm tra nếu đang trong PvP
    for battle in battles.values():
        if uid in battle.get("players", []):
            await interaction.response.send_message("⚔️ Bạn đang trong trận đấu, không thể nghỉ ngơi!", ephemeral=True)
            return

    # Kiểm tra nếu đang chiến boss
    if boss_active:
        if uid in boss_active.get("hp_by", {}):
            if boss_active["hp_by"][uid] > 0:
                await interaction.response.send_message("👹 Bạn đang chiến đấu với boss, không thể nghỉ ngơi!", ephemeral=True)
                return
            else:
                await interaction.response.send_message("💀 Bạn đã bị boss hạ gục! Hãy chờ boss bị tiêu diệt hoặc biến mất mới có thể nghỉ ngơi.", ephemeral=True)
                return
    if ultimate_boss_active and uid in ultimate_boss_active.get("hp_by", {}):
        if ultimate_boss_active["hp_by"][uid] > 0:
            await interaction.response.send_message("👺 Bạn đang chiến đấu với Ultimate Boss, không thể nghỉ ngơi!", ephemeral=True)
            return
        else:
            await interaction.response.send_message("💀 Bạn đã bị Ultimate Boss hạ gục! Hãy chờ boss bị tiêu diệt hoặc biến mất mới có thể nghỉ ngơi.", ephemeral=True)
            return
        
    team_id = player.get("team_id")
    if team_id:
        team_boss_key = f"team_{team_id}_boss"
        if team_boss_key in battles:
            boss = battles[team_boss_key]["boss"]
            if uid in boss.get("hp_by", {}):
                if boss["hp_by"][uid] > 0:
                    await interaction.response.send_message("🛡️ Bạn đang chiến đấu với Boss Thần Thoại, không thể nghỉ ngơi!", ephemeral=True)
                    return
                else:
                    await interaction.response.send_message("💀 Bạn đã bị Boss Thần Thoại hạ gục! Hãy chờ boss bị tiêu diệt hoặc biến mất mới có thể nghỉ ngơi.", ephemeral=True)
                    return

    if "battle_tower_boss" in player:
        await interaction.response.send_message("🏰 Bạn đang trong Battle Tower, không thể nghỉ ngơi!", ephemeral=True)
        return

    # Hồi đầy trạng thái
    attr = calculate_attributes(player)
    player["hp"] = attr["max_hp"]
    player["mana"] = attr["mana"]
    player["stamina"] = attr["stamina"]
    player["c_ammo"] = attr["ammo"]
    player["active_buffs"] = []

    # Hồi cho đồng hành nếu có
    companion_info = player.get("battle_companion")
    if companion_info:
        companion = companion_info.get("data")
        if companion:
            comp_stats = calculate_companion_full_stats(companion)
            companion["hp"] = comp_stats["max_hp"]
            companion["mana"] = comp_stats["mana"]
            companion["stamina"] = comp_stats["stamina"]
            companion["active_buffs"] = []

    save_players()

    await interaction.response.send_message("💤 Bạn đã nghỉ ngơi. HP, Mana và Stamina đã hồi đầy!", ephemeral=True)

class PassiveListView(discord.ui.View):
    def __init__(self, embeds: list[discord.Embed]):
        super().__init__(timeout=60)
        self.embeds = embeds
        self.current = 0
        self.total = len(embeds)
        # ẩn nút ban đầu nếu không cần
        self.prev_button.disabled = True
        if self.total <= 1:
            self.next_button.disabled = True

    @discord.ui.button(label="⬅️ Trước", style=discord.ButtonStyle.blurple)
    async def prev_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.current -= 1
        await self.update(interaction)

    @discord.ui.button(label="➡️ Sau", style=discord.ButtonStyle.blurple)
    async def next_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        self.current += 1
        await self.update(interaction)

    async def update(self, interaction: discord.Interaction):
        self.prev_button.disabled = self.current == 0
        self.next_button.disabled = self.current == self.total - 1
        await interaction.response.edit_message(embed=self.embeds[self.current], view=self)

@tree.command(name="passives_list", description="Xem danh sách kỹ năng bị động theo class")
@app_commands.describe(class_name="Tên class (warrior, mage, rogue, paladin, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter, cleric)")
async def passives_list(interaction: discord.Interaction, class_name: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    class_name = class_name.lower()
    if class_name not in ["warrior", "mage", "rogue", "paladin", "pathfinder", "oracle", "archer", "wuxia", "xianxia", "jiangwu", "dancer", "hunter", "cleric"]:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: warrior, mage, rogue, paladin, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter, cleric", ephemeral=True)
        return

    p = players[uid]
    learned = p.get("passive_skills", {})

    # Lọc kỹ năng theo class
    class_skills = [
        (key, skill) for key, skill in passive_skills.items()
        if skill.get("class") == class_name
    ]

    if not class_skills:
        await interaction.response.send_message(f"⚠️ Không có kỹ năng bị động nào cho class `{class_name}`.", ephemeral=True)
        return

    # Tạo danh sách embed phân trang mỗi 10 skill
    embeds = []
    skills_per_page = 10
    skill_items = []

    for key, skill in passive_skills.items():
        if skill.get("class") != class_name:
            continue
        level = learned.get(key, 0)
        max_level = skill.get("max_level", 10)
        desc = skill.get("desc", "Không có mô tả.")
        
        # Hiệu ứng hiện tại
        effects = skill.get("effects_per_level", {})
        effect_lines = []
        for stat, val in effects.items():
            label = EFFECT_LABELS_VI.get(stat, stat.upper())
            scaled = calculate_scaled_effect(val, level)
            if "percent" in stat or stat in ["effect_res", "crit_rate", "lifesteal_percent", "manasteal_percent"]:
                effect_lines.append(f"• {label}: +{round(scaled, 2)}%")
            elif stat == "crit_dmg":
                effect_lines.append(f"• {label}: x{round(scaled, 2)}")
            else:
                effect_lines.append(f"• {label}: +{int(scaled)}")

        field_value = (
            f"📖 {desc}\n"
            f"📊 Hiệu ứng: \n" + "\n".join(effect_lines) if effect_lines else "Không có hiệu ứng."
        )
        skill_items.append((f"🔹 {skill['name']} (`{key}`) - Lv {level}/{max_level}", field_value))

    # Phân trang
    for i in range(0, len(skill_items), skills_per_page):
        embed = discord.Embed(
            title=f"Kỹ năng bị động của class `{class_name}` (Trang {i//skills_per_page+1}/{(len(skill_items)-1)//skills_per_page+1})",
            color=discord.Color.blue()
        )
        for name, value in skill_items[i:i+skills_per_page]:
            embed.add_field(name=name, value=value, inline=False)
        embeds.append(embed)


    view = PassiveListView(embeds)
    await interaction.response.send_message(embed=embeds[0], view=view, ephemeral=True)


class SkillsPaginator(View):
    def __init__(self, interaction, skills_data, skill_type=None):
        super().__init__(timeout=60)
        self.interaction = interaction
        self.skills_data = skills_data
        self.skill_type = skill_type
        self.skills_list = [
            (key, s) for key, s in skills_data.items()
            if ("weapon_type" in s) and (skill_type is None or s["type"] == skill_type)
        ]

        self.page = 0
        self.per_page = 7
        self.max_page = (len(self.skills_list) - 1) // self.per_page
        self.message = None

        self.prev_button.disabled = True
        if self.max_page == 0:
            self.next_button.disabled = True

    def get_page_embed(self):
        start = self.page * self.per_page
        end = start + self.per_page
        page_items = self.skills_list[start:end]

        embed = discord.Embed(
            title=f"📘 Kỹ năng {'- ' + self.skill_type.upper() if self.skill_type else ''} (Trang {self.page + 1}/{self.max_page + 1})",
            description="Danh sách kỹ năng có thể học:",
            color=0x00BFFF
        )

        for key, s in page_items:
            name = s.get("name", key)
            desc = s.get("desc", "Không có mô tả.") + (" (kĩ năng đa mục tiêu)" if s.get("aoe") else "")
            weapon_type = s.get("weapon_type", "any")
            price = s.get("price", 100)
            scale = s.get("scale", None)
            mana_cost = s.get("mana_cost", 0)
            stamina_cost = s.get("stamina_cost", 0)

            cost_parts = []
            if mana_cost > 0:
                cost_parts.append(f"🧠 Mana: {mana_cost}")
            if stamina_cost > 0:
                cost_parts.append(f"💪 Stamina: {stamina_cost}")
            if scale:
                cost_parts.append(f"📈 Tỉ lệ sát thương: {int(scale * 100)}%")

            cost_text = "\n".join(cost_parts) if cost_parts else "⚙️ Không tiêu hao"

            value = (
                f"📖 {desc}\n"
                f"💰 Giá: {price} vàng\n"
                f"🗡️ Vũ khí: {WEAPON_TYPE_LABELS_VI.get(weapon_type, weapon_type)}\n"
                f"{cost_text}"
            )
            embed.add_field(name=f"🔹 {name} (`{key}`)", value=value, inline=False)

        return embed

    @discord.ui.button(label="◀️", style=discord.ButtonStyle.gray)
    async def prev_button(self, interaction: discord.Interaction, button: Button):
        if self.page > 0:
            self.page -= 1
            self.next_button.disabled = False
            if self.page == 0:
                button.disabled = True
            embed = self.get_page_embed()
            await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.gray)
    async def next_button(self, interaction: discord.Interaction, button: Button):
        if self.page < self.max_page:
            self.page += 1
            self.prev_button.disabled = False
            if self.page == self.max_page:
                button.disabled = True
            embed = self.get_page_embed()
            await interaction.response.edit_message(embed=embed, view=self)

@tree.command(name="skills", description="Xem danh sách kỹ năng có thể học")
@app_commands.describe(type="Loại kỹ năng: phys, magic, support hoặc để trống để xem tất cả")
async def skills(interaction: discord.Interaction, type: str = None):
    if not skills_data:
        await interaction.response.send_message("❗ Hiện không có kỹ năng nào.")
        return

    allowed_types = {"phys", "magic", "support", "true"}
    if type and type not in allowed_types:
        await interaction.response.send_message(
            f"❗ Loại kỹ năng không hợp lệ. Chọn một trong: {', '.join(allowed_types)}", ephemeral=True)
        return

    paginator = SkillsPaginator(interaction, skills_data, skill_type=type)
    embed = paginator.get_page_embed()
    paginator.message = await interaction.response.send_message(embed=embed, view=paginator, ephemeral=False)


@tree.command(name="learn", description="Học một kỹ năng mới")
@app_commands.describe(skill="Tên kỹ năng bạn muốn học")
async def learn(interaction: discord.Interaction, skill: str):
    await interaction.response.defer(ephemeral=True)

    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.followup.send("❗ Bạn chưa tạo nhân vật!", ephemeral=True)
        return

    if skill not in skills_data:
        await interaction.followup.send("❗ Kỹ năng không tồn tại!", ephemeral=True)
        return

    data = skills_data[skill]

    # Check weapon_type tồn tại hay không
    if "weapon_type" not in data:
        await interaction.followup.send("❗ Bạn không thể học kỹ năng của đồng hành!", ephemeral=True)
        return

    p = players[uid]
    owned_skills = p.get("owned_skills", [])
    name = data["name"]
    desc = data["desc"]
    price = data.get("price", 100)
    scale = data.get("scale", None)

    if skill in owned_skills:
        await interaction.followup.send(
            f"📘 **{name}**\n📖 {desc}\n✅ Bạn đã học kỹ năng này rồi.",
            ephemeral=True
        )
        return

    # Giao diện xác nhận học kỹ năng
    class ConfirmLearn(View):
        def __init__(self):
            super().__init__(timeout=20)

        async def disable_all(self):
            for child in self.children:
                if isinstance(child, discord.ui.Button):
                    child.disabled = True

        @discord.ui.button(label="✅ Xác nhận học", style=discord.ButtonStyle.success)
        async def confirm(self, interaction2: discord.Interaction, button: Button):
            if interaction2.user.id != interaction.user.id:
                await interaction2.response.send_message("❗ Bạn không được phép xác nhận!", ephemeral=True)
                return

            player = players.get(str(interaction.user.id))
            if player["gold"] < price:
                await self.disable_all()
                try:
                    await interaction2.message.edit(view=self)
                except discord.NotFound:
                    print("⚠️ Tin nhắn đã bị xoá khi xác nhận học.")
                await interaction2.response.send_message(
                    f"💰 Bạn không đủ vàng để học kỹ năng **{name}** ({price} vàng).",
                    ephemeral=True
                )
                return

            player["gold"] -= price
            player.setdefault("owned_skills", []).append(skill)
            save_players()

            await self.disable_all()
            try:
                await interaction2.message.edit(view=self)
            except discord.NotFound:
                print("⚠️ Tin nhắn đã bị xoá khi học kỹ năng.")
            await interaction2.response.send_message(
                f"📘 Bạn đã học kỹ năng **{name}** với giá {price} vàng!",
                ephemeral=True
            )

        @discord.ui.button(label="❌ Hủy", style=discord.ButtonStyle.danger)
        async def cancel(self, interaction2: discord.Interaction, button: Button):
            if interaction2.user.id != interaction.user.id:
                await interaction2.response.send_message("❗ Bạn không được phép hủy!", ephemeral=True)
                return

            await self.disable_all()
            try:
                await interaction.response.edit_message(view=self)
            except discord.NotFound:
                print("⚠️ Tin nhắn đã bị xoá khi hủy học.")
            await interaction2.response.send_message("❎ Đã hủy học kỹ năng.", ephemeral=True)


    mana_cost = data.get("mana_cost", 0)
    stamina_cost = data.get("stamina_cost", 0)

    cost_text = []
    if mana_cost > 0:
        cost_text.append(f"🧠 Tiêu hao Mana: {mana_cost}")
    if stamina_cost > 0:
        cost_text.append(f"💪 Tiêu hao Stamina: {stamina_cost}")
    if scale:
        cost_text.append(f"📈 Tỉ lệ sát thương: {int(scale * 100)}%")
    cost_info = "\n".join(cost_text) if cost_text else "⚙️ Kỹ năng không tốn Mana hoặc Stamina"

    view = ConfirmLearn()
    await interaction.followup.send(
        f"📘 **{name}**\n📖 {desc}\n💰 Giá: {price} vàng\n{cost_info}\n\nBạn có muốn học kỹ năng này?",
        view=view,
        ephemeral=True
    )


@tree.command(name="profile", description="Xem thông tin nhân vật của bạn")
async def profile(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    p["name"] = interaction.user.display_name
    save_players()
    attr = calculate_attributes(p)

    class_vi = {
        "unemployed": "Thất nghiệp",
        "mage": "Pháp sư",
        "warrior": "Chiến binh",
        "rogue": "Sát thủ",
        "paladin": "Thánh hiệp sĩ",
        "pathfinder": "Người dẫn đường",
        "oracle": "Tiên tri",
        "archer": "Xạ thủ",
        "wuxia": "Hiệp khách",
        "xianxia": "Tu chân",
        "jiangwu": "Võ tướng",
        "dancer": "Vũ công",
        "hunter": "Thợ săn",
        "cleric": "Linh mục"
    }.get(p.get("class", "unemployed"), "Không rõ")

    total_bonus = {"str": 0, "dex": 0, "vit": 0, "int": 0, "lck": 0, "sen": 0}

    for skill_id, level in p.get("passive_skills", {}).items():
        skill = passive_skills.get(skill_id) or advance_passives.get(skill_id)
        if not skill:
            continue
        effects = skill.get("effects_per_level", {})
        for key in total_bonus:
            if key in effects:
                total_bonus[key] += effects[key] * level

    for item in p.get("equipped_items", {}).values():
        if not isinstance(item, dict):
            continue
        bonus = item.get("bonus", {})
        for key in total_bonus:
            total_bonus[key] += bonus.get(key, 0)

    for stat in total_bonus:
        total_bonus[stat] += attr.get(stat + "_from_ring", 0)

    embed = discord.Embed(
        title=f"🔰 Thông tin nhân vật: {p['name']}",
        description=(
            f"🎯 Nghề nghiệp: **{class_vi}**\n"
            f"⭐ XP: {p.get('xp', 0)} / {attr['xp_required']}\n"
            f"💰 Vàng: {p.get('gold', 0)} | 💎 Đá quý: {p.get('gem', 0)}\n"
            f"📌 Điểm chưa dùng: {p.get('unspent_points', 0)}"
        ),
        color=discord.Color.orange()
    )

    embed.add_field(
        name="⚔️ Chỉ số cơ bản",
        value=(
            f"💪 STR: `{p['str']} (+{total_bonus['str']})` | 🎯 DEX: `{p['dex']} (+{total_bonus['dex']})`\n"
            f"🛡️ VIT: `{p['vit']} (+{total_bonus['vit']})` | 🧠 INT: `{p['int']} (+{total_bonus['int']})`\n"
            f"🍀 LCK: `{p['lck']} (+{total_bonus['lck']})` | 🧘 SEN: `{p['sen']} (+{total_bonus['sen']})`"
        ),
        inline=False
    )

    embed.add_field(
        name="🛡️ Thuộc tính chiến đấu",
        value=(
            f"❤️ HP: `{int(p.get('hp', attr['max_hp']))} / {int(attr['max_hp'])}` | 🧠 Mana: `{int(attr['mana'])}` | 💪 Stamina: `{int(attr['stamina'])}`\n"
            f"🗡️ Vũ khí: `{int(attr['weapon_damage'])}` | 🔁 Tấn công: `{int(attr.get('attack_count', 1))}`\n"
            f"⚔️ Vật lý: `{int(attr['phys_atk'])}` | 🔮 Phép: `{int(attr['magic_atk'])}`\n"
            f"🛡️ Vật lý def: `{int(attr['phys_def'])}` | 🌀 Phép def: `{int(attr['magic_def'])}`\n"
            f"💢 Crit: `{round(attr['crit_rate'], 3)}%` | 💥 Crit dmg: `x{round(attr['crit_dmg'], 4)}`\n"
            f"🌀 Khiên phép: `{int(attr['magic_barrier'])}` | 💨 Tốc độ: `{int(attr['speed'])}`\n"
            f"🎯 Chính xác: `{int(attr['accuracy'])}` | 🩸 Né tránh: `{int(attr['evasion'])}`\n"
            f"🔁 Phản kích: `{int(attr['counter'])}` | ⛔ Kháng phản: `{int(attr['counter_resist'])}`\n"
            f"🧬 Kháng hiệu ứng: `{round(attr.get('effect_res', 0), 3)}%` | 🕳️ Thấu rõ: `{int(attr['effect_pierce'])}`\n"
            f"🗡️ Xuyên giáp: `{int(attr.get('phys_pen', 0))}` | 🔮 Xuyên phép: `{int(attr.get('magic_pen', 0))}`\n"
            f"❤️‍🩹 Hút HP: `{round(attr.get('lifesteal_percent', 0), 2)}%` | 🔋 Hút MP: `{round(attr.get('manasteal_percent', 0), 2)}%`"
        ),
        inline=False
    )

    if p.get("class") in ("cleric", "paladin"):
        embed.add_field(name="🙏 Đức tin", value=f"{attr.get('faith', 0)}", inline=False)

    view = View()
    view.add_item(Button(label="📘 Xem kỹ năng chủ động", style=discord.ButtonStyle.blurple, custom_id="view_actives"))
    
    async def view_actives_callback(interaction_btn: discord.Interaction):
        embed = create_player_owned_skill_embed(p)
        await interaction_btn.response.send_message(embed=embed, ephemeral=True)

    # Gán callback cho nút
    for child in view.children:
        if isinstance(child, Button) and child.custom_id == "view_actives":
            child.callback = view_actives_callback
            break

    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

def create_player_owned_skill_embed(player):
    owned = player.get("owned_skills", [])
    if not owned:
        return discord.Embed(
            title="❌ Bạn chưa sở hữu kỹ năng chủ động nào.",
            color=discord.Color.red()
        )

    embed = discord.Embed(
        title=f"🗡️ Kỹ năng chủ động đã sở hữu - {player['name']}",
        color=discord.Color.orange()
    )

    for skill_id in owned:
        skill = unique_skills_data.get(skill_id) or skills_data.get(skill_id)
        if not skill:
            embed.add_field(name=f"❌ `{skill_id}`", value="Không tìm thấy kỹ năng này.", inline=False)
            continue

        name_line = f"🎯 **{skill.get('name', skill_id)}** (`{skill_id}`)"
        desc = skill.get("desc", "Không có mô tả.") + "(kĩ năng đa mục tiêu)" if skill.get("aoe") else ""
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
                buffs.append(f"🩹 {EFFECT_LABELS_VI.get(effect['stat'], effect['stat'])} +{amount} ({effect['duration']} lượt)")
        if "debuff" in skill:
            for effect in skill["debuff"]:
                amount = f"{effect['amount']}%" if effect.get("is_percent") else str(effect["amount"])
                buffs.append(f"💢 {EFFECT_LABELS_VI.get(effect['stat'], effect['stat'])} -{amount} ({effect['duration']} lượt)")

        value = f"{desc}\n" + "\n".join(cost + [scale] + buffs)
        embed.add_field(name=name_line, value=value.strip(), inline=False)

    return embed

@tree.command(name="equipment", description="Xem trang bị đang mặc của bạn")
async def equipment(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    equipped = players[uid].get("equipped_items", {})
    if not equipped:
        await interaction.response.send_message("🧪 Bạn chưa trang bị gì cả.", ephemeral=True)
        return

    embed = discord.Embed(
        title=f"🛡️ Trang bị đang mặc của {players[uid]['name']}",
        color=0x00CED1
    )

    slot_names = {
        "weapon": "Vũ khí",
        "armor": "Giáp",
        "helmet": "Mũ",
        "glove": "Găng tay",
        "boots": "Giày",
        "ring1": "Nhẫn 1",
        "ring2": "Nhẫn 2",
        "ring3": "Nhẫn 3",
        "ring4": "Nhẫn 4"
    }

    # Dùng để đếm số trang bị theo set
    set_counter = {}

    for slot, item in equipped.items():
        if item.get("type") != "equip":
            continue

        item_id = item.get("item_id", "???")
        rarity = item.get("rarity", "common")
        color_name = RARITY_COLORS.get(rarity, "Trắng")
        power = item.get("power", 1)
        identified = item.get("identify_count", 0)
        bonus = item.get("bonus", {})
        level = item.get("level", 0)
        stars = f"{level} ⭐" if level > 0 else ""
        value = f"{item_id} - {color_name} +{power} {stars}".strip()

        # ✨ Hiện bonus nếu đã giám định
        if identified > 0 and bonus:
            stat_names = {"str": "STR", "dex": "DEX", "int": "INT", "vit": "VIT", "lck": "LCK", "sen": "SEN"}
            stats_text = ", ".join(f"{stat_names.get(k, k.upper())} +{v}" for k, v in bonus.items())
            value += f"\n✨ {stats_text}"
        elif identified == 0:
            value += "\n🔒 Chưa giám định"
        if "durability" not in item:
            item["durability"] = calculate_max_durability(slot, power)
        durability = item.get("durability", "?")
        value += f"\n🛠️ Độ bền: {durability}"
        # 🧬 Nếu có thuộc set → hiện tên set
        info = EQUIPMENT_LIBRARY.get(item_id, {})
        set_id = info.get("set")
        if set_id:
            set_name = load_set_effects().get(set_id, {}).get("name", set_id.title())
            value += f"\n🧬 Thuộc bộ: **{set_name}**"
            set_counter[set_id] = set_counter.get(set_id, 0) + 1

        embed.add_field(
            name=f"🔹 {slot_names.get(slot, slot)}",
            value=value,
            inline=False
        )

    # Thêm phần hiển thị trạng thái các set bên dưới
    if set_counter:
        set_summary = "\n".join(
            f"🧩 **{load_set_effects().get(set_id, {}).get('name', set_id.title())}**: {count}/4 món"
            for set_id, count in set_counter.items()
        )
        embed.add_field(
            name="📦 Trạng thái Set Trang Bị",
            value=set_summary,
            inline=False
        )

    await interaction.response.send_message(
        embed=embed,
        view=RepairEquipmentView(uid, equipped),
        ephemeral=True
    )


class RepairEquipmentView(discord.ui.View):
    def __init__(self, uid, equipped):
        super().__init__(timeout=60)
        self.uid = uid
        self.equipped = equipped

        self.add_item(self.RepairButton())

    class RepairButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🔧 Sửa toàn bộ trang bị", style=discord.ButtonStyle.green)

        async def callback(self, interaction: discord.Interaction):
            player = players.get(self.view.uid)
            if not player:
                await interaction.response.send_message("❗ Người chơi không tồn tại.", ephemeral=True)
                return

            gold = player.get("gold", 0)
            total_cost = 0
            repaired_count = 0

            for slot, item in self.view.equipped.items():
                if item.get("type") != "equip":
                    continue

                slot_key = slot
                if slot.startswith("ring"):
                    slot_key = "ring"

                current_dur = item.get("durability", 0)
                power = item.get("power", 1)
                max_dur = calculate_max_durability(slot_key, power)

                if current_dur < max_dur:
                    restore_amount = max_dur - current_dur
                    cost = restore_amount * 80
                    total_cost += cost

            if total_cost == 0:
                await interaction.response.send_message("✅ Tất cả trang bị đã đầy độ bền.", ephemeral=True)
                return

            if gold < total_cost:
                await interaction.response.send_message(
                    f"❌ Bạn cần {total_cost} vàng để sửa toàn bộ, nhưng chỉ có {gold} vàng.",
                    ephemeral=True
                )
                return

            # Tiến hành sửa
            player["gold"] -= total_cost
            for slot, item in self.view.equipped.items():
                if item.get("type") != "equip":
                    continue

                slot_key = slot
                if slot.startswith("ring"):
                    slot_key = "ring"

                power = item.get("power", 1)
                max_dur = calculate_max_durability(slot_key, power)
                item["durability"] = max_dur
                repaired_count += 1

            await interaction.response.send_message(
                f"🔧 Đã sửa {repaired_count} trang bị về độ bền tối đa.\n💰 Tốn: {total_cost} vàng.",
                ephemeral=True
            )


@tree.command(name="addpoint", description="Dùng điểm thuộc tính để tăng chỉ số")
@app_commands.describe(
    stat="Chỉ số muốn tăng (str, dex, vit, int, lck, sen)",
    amount="Số điểm muốn dùng (mặc định: 1)"
)
async def addpoint(interaction: discord.Interaction, stat: str, amount: int = 1):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    stat = stat.lower()
    if stat not in ["str", "dex", "vit", "int", "lck", "sen"]:
        await interaction.response.send_message("❗ Chỉ số không hợp lệ. Dùng: str, dex, vit, int, lck", ephemeral=True)
        return

    if amount <= 0:
        await interaction.response.send_message("❗ Số điểm phải lớn hơn 0.", ephemeral=True)
        return

    available = players[uid].get("unspent_points", 0)
    if available < amount:
        await interaction.response.send_message(f"❗ Bạn chỉ có {available} điểm thuộc tính.", ephemeral=True)
        return

    players[uid][stat] += amount
    players[uid]["unspent_points"] -= amount
    save_players()
    await interaction.response.send_message(
        f"✅ Đã tăng {amount} điểm cho {stat.upper()}! Còn lại: {players[uid]['unspent_points']} điểm.",
        ephemeral=True
    )

@tree.command(name="duel", description="Thách đấu người chơi khác")
@app_commands.describe(target="Người chơi bạn muốn đấu")
async def duel(interaction: discord.Interaction, target: discord.Member):
    uid, tid = str(interaction.user.id), str(target.id)
    if uid == tid:
        return await interaction.response.send_message("❗ Không thể đấu với chính mình.", ephemeral=True)
    
    # Kiểm tra xem cả hai người chơi có tồn tại và hợp lệ
    if uid not in players or tid not in players or players[uid] is None or players[tid] is None:
        return await interaction.response.send_message("❗ Cả hai phải có nhân vật hợp lệ.", ephemeral=True)
    
    if any(uid in b["players"] or tid in b["players"] for b in battles.values()):
        return await interaction.response.send_message("❗ Một trong hai đang trong trận.", ephemeral=True)

    class ConfirmView(View):
        def __init__(self):
            super().__init__(timeout=30)
            self.value = None

        @discord.ui.button(label="Chấp nhận", style=discord.ButtonStyle.success)
        async def accept(self, i: discord.Interaction, b: Button):
            if str(i.user.id) != tid:
                return await i.response.send_message("❌ Không phải người được thách!", ephemeral=True)
            self.value = True
            self.stop()

        @discord.ui.button(label="Từ chối", style=discord.ButtonStyle.danger)
        async def decline(self, i: discord.Interaction, b: Button):
            if str(i.user.id) != tid:
                return await i.response.send_message("❌ Không phải người được thách!", ephemeral=True)
            self.value = False
            self.stop()

    view = ConfirmView()
    await interaction.response.send_message(
        f"🤺 {target.mention}, bạn có chấp nhận lời thách đấu từ **{players[uid]['name']}** không?",
        view=view
    )
    await view.wait()
    if view.value is None:
        return await interaction.edit_original_response(content="⌛ Hết thời gian. Hủy trận.", view=None)
    if not view.value:
        return await interaction.edit_original_response(content="❌ Từ chối thách đấu.", view=None)

    # Initialize battle
    p1, p2 = players[uid], players[tid]
    comp1 = None
    if p1.get("battle_companion") and isinstance(p1["battle_companion"], dict):
        comp1 = p1["battle_companion"].get("data")
    comp2 = None
    if p2.get("battle_companion") and isinstance(p2["battle_companion"], dict):
        comp2 = p2["battle_companion"].get("data")
    
    battle_id = f"{uid}_{tid}_{random.randint(1000,9999)}"
    battles[battle_id] = {
        "players": [uid, tid],
        "entities": {},
        "turn_index": 0,
        "channel": interaction.channel
    }

    # Set up entities with explicit uid
    entities = []
    stats1 = calculate_attributes(p1)
    p1["uid"] = uid  # Ensure player has uid
    entities.append(("player", p1, stats1["speed"], uid))
    if comp1:
        stats1c = calculate_companion_full_stats(comp1)
        comp1["uid"] = uid  # Assign owner's uid to companion
        entities.append(("companion", comp1, stats1c["speed"], f"{uid}_comp"))
    stats2 = calculate_attributes(p2)
    p2["uid"] = tid  # Ensure player has uid
    entities.append(("player", p2, stats2["speed"], tid))
    if comp2:
        stats2c = calculate_companion_full_stats(comp2)
        comp2["uid"] = tid  # Assign owner's uid to companion
        entities.append(("companion", comp2, stats2c["speed"], f"{tid}_comp"))

    # Sort by speed
    turn_order = sorted(entities, key=lambda x: x[2], reverse=True)
    battles[battle_id]["turn_order"] = turn_order
    battles[battle_id]["entities"] = {
        uid: {"data": p1, "hp": stats1["max_hp"], "mana": stats1["mana"], "stamina": stats1["stamina"], "barrier": stats1.get("magic_barrier", 0), "active_buffs": [], "stats": stats1},
        tid: {"data": p2, "hp": stats2["max_hp"], "mana": stats2["mana"], "stamina": stats2["stamina"], "barrier": stats2.get("magic_barrier", 0), "active_buffs": [], "stats": stats2}
    }
    if comp1:
        battles[battle_id]["entities"][f"{uid}_comp"] = {"data": comp1, "hp": stats1c["max_hp"], "mana": stats1c["mana"], "stamina": stats1c["stamina"], "barrier": stats1c.get("magic_barrier", 0), "active_buffs": [], "stats": stats1c}
    if comp2:
        battles[battle_id]["entities"][f"{tid}_comp"] = {"data": comp2, "hp": stats2c["max_hp"], "mana": stats2c["mana"], "stamina": stats2c["stamina"], "barrier": stats2c.get("magic_barrier", 0), "active_buffs": [], "stats": stats2c}

    await interaction.edit_original_response(
        content=f"⚔️ Trận đấu **{p1['name']}** vs **{p2['name']}** đã bắt đầu!", view=None
    )
    await process_duel_turns(interaction, battle_id)

async def process_duel_turns(interaction, battle_id):
    """Process turn-based duel with players and companions"""
    battle = battles.get(battle_id)
    if not battle:
        return

    client = interaction.client  # Get the bot client to fetch users
    while any(e["hp"] > 0 for eid, e in battle["entities"].items() if not eid.endswith("_comp")):
        # Get teams for targeting
        team1 = [e for e in battle["entities"].keys() if e.startswith(battle["players"][0]) and battle["entities"][e]["hp"] > 0]
        team2 = [e for e in battle["entities"].keys() if e.startswith(battle["players"][1]) and battle["entities"][e]["hp"] > 0]

        # Check win condition at the start of the loop
        if not team1 or not team2:
            winner_id = battle["players"][0] if team1 else battle["players"][1] if team2 else None
            if winner_id:
                loser_id = battle["players"][0] if winner_id != battle["players"][0] else battle["players"][1]
                await battle["channel"].send(f"🏆 **{battle['entities'][winner_id]['data']['name']}** thắng **{battle['entities'][loser_id]['data']['name']}**!")
            else:
                await battle["channel"].send("🏁 Trận đấu kết thúc hòa!")
            del battles[battle_id]
            return

        turn_order = battle["turn_order"]
        index = battle["turn_index"] % len(turn_order)
        entity_type, entity, _, entity_id = turn_order[index]  # Include entity_id from turn_order
        battle["turn_index"] = index + 1

        if battle["entities"][entity_id]["hp"] <= 0:
            print(f"Skipping dead entity: {entity_type}, {entity.get('name', '???')}, HP: {battle['entities'][entity_id]['hp']}")
            continue

        if entity_type == "player":
            player = entity
            player["uid"] = entity_id  # Ensure uid is set
            # Fetch the correct user for the current player's turn
            target_user = client.get_user(int(entity_id))
            if not target_user:
                # If user not found, auto-lose for that player
                battle["entities"][entity_id]["hp"] = 0
                await battle["channel"].send(
                    f"⚠️ **{entity.get('name', '???')}** không có mặt trong server, tự động thua!"
                )
                # Recheck win condition
                team1 = [e for e in battle["entities"].keys() if e.startswith(battle["players"][0]) and battle["entities"][e]["hp"] > 0]
                team2 = [e for e in battle["entities"].keys() if e.startswith(battle["players"][1]) and battle["entities"][e]["hp"] > 0]
                if not team1 or not team2:
                    winner_id = battle["players"][0] if team1 else battle["players"][1] if team2 else None
                    if winner_id:
                        loser_id = battle["players"][0] if winner_id != battle["players"][0] else battle["players"][1]
                        await battle["channel"].send(f"🏆 **{battle['entities'][winner_id]['data']['name']}** thắng **{battle['entities'][loser_id]['data']['name']}**!")
                    else:
                        await battle["channel"].send("🏁 Trận đấu kết thúc hòa!")
                    del battles[battle_id]
                    return
                continue  # Skip to next turn
            await send_duel_turn_view(interaction, battle_id, player, team1, team2, target_user)
            return  # Wait for player input
        elif entity_type == "companion":
            companion = entity
            owner_id = entity_id.replace("_comp", "")
            owner = battle["entities"][owner_id]["data"]
            target_team = team2 if owner_id == battle["players"][0] else team1
            if target_team:
                target_id = random.choice(target_team)  # Simple random target selection
                target = battle["entities"][target_id]["data"]
                msg = await companion_attack_pvp(interaction, companion, target, owner, battle_id, target_team)
                await battle["channel"].send(msg)
                await asyncio.sleep(2)  # 2-second delay

                # Check win condition again after companion's turn
                team1 = [e for e in battle["entities"].keys() if e.startswith(battle["players"][0]) and battle["entities"][e]["hp"] > 0]
                team2 = [e for e in battle["entities"].keys() if e.startswith(battle["players"][1]) and battle["entities"][e]["hp"] > 0]
                if not team1 or not team2:
                    winner_id = battle["players"][0] if team1 else battle["players"][1] if team2 else None
                    if winner_id:
                        loser_id = battle["players"][0] if winner_id != battle["players"][0] else battle["players"][1]
                        await battle["channel"].send(f"🏆 **{battle['entities'][winner_id]['data']['name']}** thắng **{battle['entities'][loser_id]['data']['name']}**!")
                    else:
                        await battle["channel"].send("🏁 Trận đấu kết thúc hòa!")
                    del battles[battle_id]
                    return

async def send_duel_turn_view(interaction, battle_id, player, team1, team2, target_user):
    if player.get("hp", 0) <= 0:
        battle = battles.get(battle_id)
        battle["entities"][player["uid"]]["hp"] = 0
        await interaction.followup.send(f"💀 **{player['name']}** đã bị hạ gục!", ephemeral=False)
        await process_duel_turns(interaction, battle_id)
        return

    embed = discord.Embed(
        title=f"Lượt của {player['name']}",
        description="🧠 Chọn một kỹ năng và mục tiêu để tấn công! (Bạn có 30 giây)",
        color=discord.Color.blue()
    )
    # Send the view to the correct player
    await interaction.followup.send(embed=embed, view=DuelSkillSelectView(player, battle_id, team1, team2, interaction), ephemeral=True, user=target_user)

def format_buff_label(buff):
    """Format a buff or debuff for display"""
    try:
        stat = buff["stat"]
        amount = buff["amount"]
        is_percent = buff.get("is_percent", False)
        duration = buff.get("duration", 1)
        label = EFFECT_LABELS_VI.get(stat, stat)
        return f"{label}{'' if amount < 0 else '+'}{amount}{'%' if is_percent else ''} ({duration} lượt)"
    except (KeyError, TypeError):
        return "Hiệu ứng không xác định"

async def companion_attack_pvp(interaction, companion, boss, owner, battle_id, target_team):
    """Handle companion attack in PvP"""
    battle = battles.get(battle_id)
    if not companion or companion.get("hp", 0) <= 0:
        return f"💀 Đồng hành **{companion.get('name', 'Unknown')}** đã bị hạ gục!"

    companion_stats = calculate_companion_full_stats(companion)
    companion_with_stats = companion.copy()
    companion_with_stats["stats"] = companion_stats
    companion_with_stats["uid"] = companion["uid"]

    skills = companion.get("offensives", [])
    chosen_skill = None
    if skills:
        skill_index = companion.get("skill_index", 0)
        for offset in range(len(skills)):
            i = (skill_index + offset) % len(skills)
            skill_id = skills[i].get("id") if isinstance(skills[i], dict) else skills[i]
            skill_data = skills_data.get(skill_id)
            if not skill_data:
                continue
            if skill_data.get("type") == "magic" and companion.get("mana", 0) < skill_data.get("mana_cost", 0):
                continue
            if skill_data.get("type") == "phys" and companion.get("stamina", 0) < skill_data.get("stamina_cost", 0):
                continue
            chosen_skill = skill_data
            companion["skill_index"] = (i + 1) % len(skills)
            break

    team_targets = target_team if chosen_skill and chosen_skill.get("aoe", False) else None
    return await process_pvp_turn(interaction, attacker=companion_with_stats, target=boss, owner=owner, is_player=False, team_targets=team_targets, battle_id=battle_id)

class DuelSkillSelectView(View):
    def __init__(self, player, battle_id, team1, team2, interaction, target_user):
        super().__init__(timeout=30)
        self.player = player
        self.battle_id = battle_id
        self.team1 = team1
        self.team2 = team2
        self.selected_skill = None
        self.interaction = interaction
        self.target_user = target_user

        skills = player.get("equipped_skills", [None] * 4)
        for i, skill_id in enumerate(skills):
            label = f"Kỹ năng {i+1}"
            disabled = not skill_id
            style = ButtonStyle.primary if not disabled else ButtonStyle.secondary
            button = Button(label=label, style=style, custom_id=f"skill_{i+1}", disabled=disabled)
            button.callback = self.make_skill_callback(i + 1)
            self.add_item(button)

        # Add target selection buttons
        battle = battles.get(battle_id)
        opponent_id = [p for p in battle["players"] if p != player["uid"]][0]
        for eid in self.team2:
            entity = battle["entities"][eid]["data"]
            if battle["entities"][eid]["hp"] > 0:
                label = f"{entity['name']} (❤️ {battle['entities'][eid]['hp']:,})"
                button = Button(label=label, style=ButtonStyle.secondary, custom_id=f"target_{eid}")
                button.callback = self.make_target_callback(eid)
                self.add_item(button)

        # Add status view button
        status_button = Button(label="📊 Xem trạng thái", style=ButtonStyle.secondary, custom_id="view_status", row=2)
        status_button.callback = self.view_status_callback
        self.add_item(status_button)

        # Add surrender button
        surrender_button = Button(label="🏳️ Đầu hàng", style=discord.ButtonStyle.danger, custom_id="surrender", row=2)
        surrender_button.callback = self.surrender
        self.add_item(surrender_button)

    def make_skill_callback(self, slot):
        async def callback(interaction: discord.Interaction):
            if str(interaction.user.id) != self.player["uid"]:
                await interaction.response.send_message("❌ Không phải lượt của bạn!", ephemeral=True)
                return
            self.selected_skill = slot
            self.interaction = interaction
            await interaction.response.defer(ephemeral=True)
        return callback

    def make_target_callback(self, target_id):
        async def callback(interaction: discord.Interaction):
            if str(interaction.user.id) != self.player["uid"]:
                await interaction.response.send_message("❌ Không phải lượt của bạn!", ephemeral=True)
                return
            if not self.selected_skill:
                await interaction.response.send_message("❗ Vui lòng chọn kỹ năng trước!", ephemeral=True)
                return
            battle = battles.get(self.battle_id)
            skill_id = self.player.get("equipped_skills", [None] * 4)[self.selected_skill - 1]
            skill_data = skills_data.get(skill_id)
            targets = self.team2 if skill_data and skill_data.get("aoe", False) else [target_id]
            await handle_skill_use_pvp(interaction, self.player, self.selected_skill, targets, self.battle_id)
            self.stop()
        return callback

    async def view_status_callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.player["uid"]:
            await interaction.response.send_message("❌ Không phải lượt của bạn!", ephemeral=True)
            return
        battle = battles.get(self.battle_id)
        embed = discord.Embed(
            title="📊 Trạng thái trận đấu",
            description="HP và hiệu ứng hiện tại của cả hai bên.",
            color=discord.Color.green()
        )
        for team, team_name in [(self.team1, "Đội bạn"), (self.team2, "Đội đối thủ")]:
            for eid in team:
                entity = battle["entities"][eid]["data"]
                hp = battle["entities"][eid]["hp"]
                status = f"💀 Đã bị hạ gục" if hp <= 0 else f"❤️ {hp:,}"
                buffs = battle["entities"][eid]["active_buffs"]
                buff_list = [format_buff_label(buff) for buff in buffs] if buffs else ["Không có hiệu ứng"]
                embed.add_field(
                    name=f"{entity['name']} ({'Đồng hành' if eid.endswith('_comp') else 'Người chơi'})",
                    value=f"{status}\n**Hiệu ứng**: {', '.join(buff_list)}",
                    inline=False
                )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    async def surrender(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.player["uid"]:
            await interaction.response.send_message("❌ Không phải lượt của bạn!", ephemeral=True)
            return
        battle = battles.get(self.battle_id)
        winner_id = [p for p in battle["players"] if p != self.player["uid"]][0]
        msg = f"🏳️ **{self.player['name']}** đầu hàng. **{battle['entities'][winner_id]['data']['name']}** thắng!"
        await battle["channel"].send(msg)
        del battles[self.battle_id]
        self.stop()

    async def on_timeout(self):
        battle = battles.get(self.battle_id)
        if not battle:
            return
        if self.player.get("hp", 0) <= 0 or all(battle["entities"][eid]["hp"] <= 0 for eid in self.team2):
            return
        await battle["channel"].send(f"⏰ **{self.player['name']}** đã bỏ qua lượt do không chọn kỹ năng!")
        battle["entities"][self.player["uid"]]["hp"] = 0  # Auto-lose on timeout
        await process_duel_turns(self.interaction, self.battle_id)

async def handle_skill_use_pvp(interaction, player, slot, team_targets, battle_id):
    """Handle player skill use in PvP"""
    battle = battles.get(battle_id)
    if not battle:
        await interaction.followup.send("❗ Trận đấu đã kết thúc.", ephemeral=True)
        return

    skills = player.get("equipped_skills", [None] * 4)
    skill_id = skills[slot - 1]
    if not skill_id:
        await interaction.followup.send("❗ Slot kỹ năng trống.", ephemeral=True)
        return

    skill = skills_data.get(skill_id)
    if not skill:
        await interaction.followup.send(f"❗ Kỹ năng **{skill_id}** không tồn tại.", ephemeral=True)
        return

    # Find owner for companion
    owner_id = player["uid"]
    companion = player.get("battle_companion", {}).get("data")
    team1 = [e for e in battle["entities"].keys() if e.startswith(owner_id) and battle["entities"][e]["hp"] > 0]
    team2 = [e for e in battle["entities"].keys() if not e.startswith(owner_id) and battle["entities"][e]["hp"] > 0]
    target = battle["entities"][team_targets[0]]["data"] if team_targets else None
    msg = await process_pvp_turn(interaction, attacker=player, target=target, owner=player, is_player=True, team_targets=team_targets, battle_id=battle_id)
    await battle["channel"].send(msg)
    await asyncio.sleep(2)  # Delay after player turn

    # Update battle state
    for eid in battle["entities"]:
        battle["entities"][eid]["hp"] = min(battle["entities"][eid]["stats"]["max_hp"], battle["entities"][eid]["hp"])
        battle["entities"][eid]["mana"] = min(battle["entities"][eid]["stats"]["mana"], battle["entities"][eid]["mana"])
        battle["entities"][eid]["stamina"] = min(battle["entities"][eid]["stats"]["stamina"], battle["entities"][eid]["stamina"])

    # Check win condition
    team1_alive = any(battle["entities"][eid]["hp"] > 0 for eid in team1)
    team2_alive = any(battle["entities"][eid]["hp"] > 0 for eid in team2)
    if not team1_alive or not team2_alive:
        winner_id = battle["players"][0] if team1_alive else battle["players"][1] if team2_alive else None
        if winner_id:
            loser_id = battle["players"][0] if winner_id != battle["players"][0] else battle["players"][1]
            await battle["channel"].send(f"🏆 **{battle['entities'][winner_id]['data']['name']}** thắng **{battle['entities'][loser_id]['data']['name']}**!")
        else:
            await battle["channel"].send("🏁 Trận đấu kết thúc hòa!")
        del battles[battle_id]
        return

    await process_duel_turns(interaction, battle_id)

async def process_pvp_turn(interaction, attacker, target=None, owner=None, is_player=False, slot=None, team_targets=None, battle_id=None):
    """Xử lý lượt tấn công của một thực thể (player hoặc companion) trong PvP"""
    battle = battles.get(battle_id)
    if not battle:
        return "⚠️ Trận đấu không tồn tại!"
    if not attacker or (not target and not team_targets):
        return "⚠️ Thực thể hoặc mục tiêu không hợp lệ!"

    companion_classes = {"Striker", "Guardian", "Sage", "Sensate"}
    target_class = attacker.get("class")
    if target_class in companion_classes:
        stats = calculate_companion_full_stats(attacker)
    else:
        stats = calculate_attributes(attacker)
    if not stats:
        return f"⚠️ Lỗi: Không tìm thấy chỉ số cho **{attacker.get('name', 'Unknown')}**!"

    if attacker.get("hp", 0) <= 0:
        return f"💀 **{attacker.get('name', 'Unknown')}** đã bị hạ gục!"

    # Xác định mục tiêu
    targets = team_targets if team_targets else [target]
    if not any(t.get("hp", 0) > 0 for t in targets):
        return f"⚰️ Không còn mục tiêu để tấn công!"

    # Lấy kỹ năng
    skills = attacker.get("equipped_skills", []) if is_player else attacker.get("offensives", [])
    chosen_skill = None
    msg = f"✨ **{attacker['name']}** "

    if is_player and slot is not None:
        skill_id = skills[slot - 1]
        if not skill_id:
            return "❗ Slot kỹ năng trống!"
        chosen_skill = skills_data.get(skill_id)
        if not chosen_skill:
            return f"❗ Kỹ năng **{skill_id}** không tồn tại!"
    elif skills:
        skill_index = attacker.get("skill_index", 0)
        for offset in range(len(skills)):
            i = (skill_index + offset) % len(skills)
            skill_id = skills[i] if isinstance(skills[i], str) else skills[i].get("id")
            skill_data = skills_data.get(skill_id)
            if not skill_data:
                continue
            if skill_data.get("type") == "magic" and attacker.get("mana", 0) < skill_data.get("mana_cost", 0):
                continue
            if skill_data.get("type") == "phys" and attacker.get("stamina", 0) < skill_data.get("stamina_cost", 0):
                continue
            chosen_skill = skill_data
            attacker["skill_index"] = (i + 1) % len(skills)
            break

    # Kiểm tra vũ khí cho người chơi
    if is_player:
        equipped_weapon = attacker.get("equipped_items", {}).get("weapon", {})
        weapon_id = equipped_weapon.get("item_id")
        weapon_data = EQUIPMENT_LIBRARY.get(weapon_id, {})
        current_weapon_type = weapon_data.get("weapon_type", None)
        if chosen_skill and chosen_skill.get("weapon_type", "any") != "any" and chosen_skill["weapon_type"] != current_weapon_type:
            return f"❗ Kỹ năng yêu cầu vũ khí **{chosen_skill['weapon_type']}**, bạn đang dùng **{current_weapon_type or 'không rõ'}**."
        if chosen_skill and chosen_skill.get("weapon_type") == "revolver":
            ammo = attacker.get("c_ammo", 0)
            if ammo < 1:
                return "❗ Không còn đạn."

    # Xử lý kỹ năng hỗ trợ (buff/heal)
    if chosen_skill and chosen_skill["type"] == "support":
        if is_player and chosen_skill.get("aoe") and attacker.get("team_id"):
            team_id = attacker["team_id"]
            team_members = [p for p in battle["entities"].values() if p["data"].get("uid", "").startswith(attacker["uid"].split("_")[0]) and p["hp"] > 0]
        else:
            team_members = [attacker]

        faith = stats.get("faith", 0) if attacker.get("class") in ("cleric", "paladin") else 0
        if attacker.get("mana", 0) < chosen_skill.get("mana_cost", 0):
            return f"❗ Không đủ mana để sử dụng **{chosen_skill['name']}**!"
        attacker["mana"] -= chosen_skill.get("mana_cost", 0)

        total_buff_msgs = []
        for member in team_members:
            if not member:
                continue
            member_data = member if is_player else member["data"]
            target_stats = calculate_attributes(member_data) if member_data.get("class") not in companion_classes else calculate_companion_full_stats(member_data)
            member_data.setdefault("active_buffs", [])
            buff_msgs = []

            for buff in chosen_skill.get("support", []):
                stat = buff["stat"]
                orig_amt = buff["amount"]
                amt = orig_amt * (1 + faith * 0.0001)
                is_percent = buff.get("is_percent", False)
                duration = buff.get("duration", 1)

                if stat == "revive":
                    if member_data.get("hp", 0) > 0:
                        buff_msgs.append(f"⚠️ {member_data['name']} đang sống, không thể hồi sinh!")
                    else:
                        revived = 1000
                        member_data["hp"] = revived
                        battle["entities"][member_data["uid"]]["hp"] = revived
                        buff_msgs.append(f"✨ {member_data['name']} hồi sinh với {revived} HP!")
                    continue
                if member_data.get("hp", 0) <= 0:
                    buff_msgs.append(f"💀 {member_data['name']} đã gục, không nhận hiệu ứng **{stat}**.")
                    continue

                if stat == "hp":
                    healed = int(target_stats["max_hp"] * amt / 100) if is_percent else int(amt)
                    member_data["hp"] = min(target_stats["max_hp"], member_data.get("hp", target_stats["max_hp"]) + healed)
                    battle["entities"][member_data["uid"]]["hp"] = member_data["hp"]
                    buff_msgs.append(f"💚 Hồi {healed} HP")
                elif stat == "mana":
                    recovered = int(target_stats["mana"] * amt / 100) if is_percent else int(amt)
                    member_data["mana"] = min(target_stats["mana"], member_data.get("mana", target_stats["mana"]) + recovered)
                    battle["entities"][member_data["uid"]]["mana"] = member_data["mana"]
                    buff_msgs.append(f"🔋 Hồi {recovered} mana")
                elif stat == "stamina":
                    recovered = int(target_stats["stamina"] * amt / 100) if is_percent else int(amt)
                    member_data["stamina"] = min(target_stats["stamina"], member_data.get("stamina", target_stats["stamina"]) + recovered)
                    battle["entities"][member_data["uid"]]["stamina"] = member_data["stamina"]
                    buff_msgs.append(f"🔋 Hồi {recovered} thể lực")
                elif stat == "ammo_refill":
                    member_data["c_ammo"] = 6
                    battle["entities"][member_data["uid"]]["c_ammo"] = 6
                    buff_msgs.append(f"🔫 Nạp đầy 6 đạn")
                else:
                    buff_data = {"stat": stat, "amount": amt, "is_percent": is_percent, "duration": duration}
                    member_data["active_buffs"].append(buff_data)
                    battle["entities"][member_data["uid"]]["active_buffs"] = member_data["active_buffs"]
                    label = EFFECT_LABELS_VI.get(stat, stat)
                    buff_msgs.append(f"{label}+{amt}{'%' if is_percent else ''} ({duration} lượt)")

                    companion_info = member_data.get("battle_companion")
                    if companion_info:
                        companion = companion_info.get("data")
                        if companion and companion.get("hp", calculate_companion_full_stats(companion)["max_hp"]) > 0:
                            companion.setdefault("active_buffs", []).append(buff_data.copy())
                            battle["entities"][f"{member_data['uid']}_comp"]["active_buffs"] = companion["active_buffs"]
                            buff_msgs.append(f"🐾 Companion **{companion.get('name', '???')}** nhận {label}")

            if buff_msgs:
                total_buff_msgs.append(f"🔹 **{member_data['name']}**: {', '.join(buff_msgs)}")

        if is_player and attacker.get("class") in ("cleric", "paladin") and len(team_members) > 1:
            attacker["bonus_faith"] = attacker.get("bonus_faith", 0) + 10
            battle["entities"][attacker["uid"]]["bonus_faith"] = attacker["bonus_faith"]

        msg += f"dùng **{chosen_skill['name']}**:\n✨ Hiệu ứng:\n" + "\n".join(total_buff_msgs)
        reduce_active_buffs(attacker)
        battle["entities"][attacker["uid"]]["active_buffs"] = attacker["active_buffs"]
        attacker["stamina"] = min(stats["stamina"], attacker.get("stamina", stats["stamina"]) + 50 + stats.get("stamina_regen", 0))
        attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + stats.get("mana_regen", 0))
        attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + stats.get("hp_regen", 0))
        battle["entities"][attacker["uid"]]["stamina"] = attacker["stamina"]
        battle["entities"][attacker["uid"]]["mana"] = attacker["mana"]
        battle["entities"][attacker["uid"]]["hp"] = attacker["hp"]
        if is_player and "weapon" in attacker.get("equipped_items", {}):
            attacker["equipped_items"]["weapon"]["durability"] = max(
                0, attacker["equipped_items"]["weapon"].get("durability", 100) - 2
            )
            battle["entities"][attacker["uid"]]["equipped_items"] = attacker["equipped_items"]
            if attacker["equipped_items"]["weapon"]["durability"] <= 50:
                msg += f"\n⚠️ Vũ khí sắp hỏng! ({attacker['equipped_items']['weapon']['durability']} độ bền)"
        return msg

    # Xử lý tấn công
    if not chosen_skill:
        msg += "tấn công thường:\n"
        base_dmg = stats["phys_atk"]
    else:
        msg += f"dùng **{chosen_skill['name']}**:\n"
        if chosen_skill.get("type") == "phys" and attacker.get("stamina", 0) < chosen_skill.get("stamina_cost", 0):
            return f"❗ Không đủ thể lực để sử dụng **{chosen_skill['name']}**!"
        if chosen_skill.get("type") in ("magic", "true") and attacker.get("mana", 0) < chosen_skill.get("mana_cost", 0):
            return f"❗ Không đủ mana để sử dụng **{chosen_skill['name']}**!"
        if chosen_skill.get("type") == "phys":
            attacker["stamina"] -= chosen_skill.get("stamina_cost", 0)
        else:
            attacker["mana"] -= chosen_skill.get("mana_cost", 0)
        base_dmg = stats["faith" if chosen_skill["type"] == "true" else "phys_atk" if chosen_skill["type"] == "phys" else "magic_atk"] * chosen_skill.get("scale", 1.0)
        base_dmg *= (stats.get("weapon_damage", 0) / 100)
    battle["entities"][attacker["uid"]]["stamina"] = attacker["stamina"]
    battle["entities"][attacker["uid"]]["mana"] = attacker["mana"]

    # Xử lý kỹ năng buff
    buff_msgs = []
    if chosen_skill and "support" in chosen_skill:
        attacker.setdefault("active_buffs", [])
        for buff in chosen_skill["support"]:
            stat = buff["stat"]
            amt = buff["amount"]
            is_percent = buff.get("is_percent", False)
            duration = buff.get("duration", 1)
            if stat == "hp":
                healed = int(stats["max_hp"] * amt / 100) if is_percent else int(amt)
                attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + healed)
                battle["entities"][attacker["uid"]]["hp"] = attacker["hp"]
                buff_msgs.append(f"💚 Hồi {healed} HP")
            elif stat == "mana":
                recovered = int(stats["mana"] * amt / 100) if is_percent else int(amt)
                attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + recovered)
                battle["entities"][attacker["uid"]]["mana"] = attacker["mana"]
                buff_msgs.append(f"🔋 Hồi {recovered} mana")
            else:
                attacker["active_buffs"].append({"stat": stat, "amount": amt, "is_percent": is_percent, "duration": duration})
                battle["entities"][attacker["uid"]]["active_buffs"] = attacker["active_buffs"]
                label = EFFECT_LABELS_VI.get(stat, stat)
                buff_msgs.append(f"{label}+{amt}{'%' if is_percent else ''} ({duration} lượt)")
        stats = calculate_attributes(attacker) if attacker.get("class") not in companion_classes else calculate_companion_full_stats(attacker)

    # Tấn công các mục tiêu
    total_dmg = 0
    crit_count = 0
    hit_count = 0
    debuff_msgs = []
    attack_times = int(stats.get("attack_count", 1))
    base_acc = stats.get("accuracy", 100)

    for t in targets:
        if t.get("hp", 0) <= 0:
            continue
        target_class = t.get("class")
        target_stats = calculate_companion_full_stats(t) if target_class in companion_classes else calculate_attributes(t)

        target_eva = target_stats.get("evasion", 0)
        target_dmg = 0
        target_crit_count = 0
        target_hit_count = 0
        for _ in range(attack_times):
            hit_chance = base_acc / (base_acc + target_eva) if base_acc + target_eva > 0 else 1.0
            if random.random() > hit_chance:
                target_eva *= 0.9
                continue
            target_hit_count += 1
            is_crit = random.random() < stats.get("crit_rate", 0) / 100 if chosen_skill and chosen_skill["type"] == "phys" else False
            if is_crit:
                target_crit_count += 1
            dmg = int(base_dmg * (stats.get("crit_dmg", 1.5) if is_crit else 1))
            target_dmg += dmg
        hit_count += target_hit_count
        crit_count += target_crit_count

        # Tính giảm sát thương
        if not chosen_skill or chosen_skill["type"] != "true":
            reduction = calculate_damage_reduction(
                target_stats["phys_def" if not chosen_skill or chosen_skill["type"] == "phys" else "magic_def"],
                stats.get("phys_pen" if not chosen_skill or chosen_skill["type"] == "phys" else "magic_pen", 0)
            )
            final_dmg = int(target_dmg * (1 - reduction))
        else:
            final_dmg = int(target_dmg)

        # Xử lý khiên phép
        barrier = battle["entities"][t["uid"]].get("barrier", 0)
        if barrier > 0:
            if final_dmg <= barrier:
                battle["entities"][t["uid"]]["barrier"] -= final_dmg
                buff_msgs.append(f"🛡️ Khiên phép của **{t['name']}** hấp thụ hết ({battle['entities'][t['uid']]['barrier']} còn)")
                final_dmg = 0
            else:
                final_dmg -= barrier
                battle["entities"][t["uid"]]["barrier"] = 0
                buff_msgs.append(f"🛡️ Khiên phép của **{t['name']}** bị phá!")
        final_dmg = min(t["hp"], final_dmg)
        t["hp"] -= final_dmg
        battle["entities"][t["uid"]]["hp"] = t["hp"]
        total_dmg += final_dmg
        msg += f"🗡️ Gây {final_dmg:,} sát thương lên **{t['name']}**! (❤️ {t['hp']:,} còn)\n"
        if t['hp'] <= 0:
            msg += f"☠️ **{t['name']}** đã bị á hự!\n"

        # Xử lý debuff
        if chosen_skill and "debuff" in chosen_skill:
            t.setdefault("active_buffs", [])
            battle["entities"][t["uid"]]["active_buffs"] = t["active_buffs"]
            for debuff in chosen_skill["debuff"]:
                effect_res = target_stats.get("effect_res", 1)
                effect_pierce = stats.get("effect_pierce", 0)
                chance = (effect_res * (1 - (effect_pierce * 0.001))) / 100
                if random.random() < chance:
                    debuff_msgs.append(f"🛡️ **{t['name']}** kháng **{EFFECT_LABELS_VI.get(debuff['stat'], debuff['stat'])}**")
                    continue
                t["active_buffs"].append({
                    "stat": debuff["stat"],
                    "amount": debuff["amount"],
                    "is_percent": debuff.get("is_percent", False),
                    "duration": debuff.get("duration", 1),
                    "source_uid": attacker.get("uid") if is_player else None
                })
                battle["entities"][t["uid"]]["active_buffs"] = t["active_buffs"]
                label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
                debuff_msgs.append(f"{label}{debuff['amount']} ({debuff['duration']} lượt)")

    if total_dmg <= 0:
        msg += f"🗡️ Tấn công đã bị né hết!\n"

    # Xử lý lifesteal và manasteal
    lifesteal = int(total_dmg * stats.get("lifesteal_percent", 0) / 100)
    manasteal = int(total_dmg * stats.get("manasteal_percent", 0) / 100)
    if lifesteal > 0:
        msg += f"❤️ Hút {lifesteal} HP\n"
        attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + lifesteal)
        battle["entities"][attacker["uid"]]["hp"] = attacker["hp"]
    if manasteal > 0:
        msg += f"💠 Hút {manasteal} mana\n"
        attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + manasteal)
        battle["entities"][attacker["uid"]]["mana"] = attacker["mana"]

    # Xử lý sát thương từ debuff
    for t in targets:
        if t.get("hp", 0) <= 0:
            continue
        target_stats = calculate_companion_full_stats(t) if t.get("class") in companion_classes else calculate_attributes(t)
        total_hp_loss = 0
        for buff in t.get("active_buffs", []):
            if buff["stat"] == "hp":
                amt = buff["amount"]
                is_percent = buff.get("is_percent", False)
                source_uid = buff.get("source_uid")
                sen_limit = -999999 if not source_uid or source_uid not in players else calculate_attributes(players[source_uid]).get("damage_overtime", 250)
                hp_loss = max(int(target_stats["max_hp"] * amt / 100) if is_percent else int(amt), -sen_limit)
                total_hp_loss += hp_loss
        if total_hp_loss < 0:
            t["hp"] += total_hp_loss
            battle["entities"][t["uid"]]["hp"] = t["hp"]
            msg += f"☠️ **{t['name']}** mất {abs(total_hp_loss)} HP từ debuff!\n"

    # Cập nhật tài nguyên và độ bền vũ khí
    attacker["stamina"] = min(stats["stamina"], attacker.get("stamina", stats["stamina"]) + 50 + stats.get("stamina_regen", 0))
    attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + stats.get("mana_regen", 0))
    attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + stats.get("hp_regen", 0))
    battle["entities"][attacker["uid"]]["stamina"] = attacker["stamina"]
    battle["entities"][attacker["uid"]]["mana"] = attacker["mana"]
    battle["entities"][attacker["uid"]]["hp"] = attacker["hp"]
    reduce_active_buffs(attacker)
    battle["entities"][attacker["uid"]]["active_buffs"] = attacker["active_buffs"]
    if is_player and "weapon" in attacker.get("equipped_items", {}):
        attacker["equipped_items"]["weapon"]["durability"] = max(
            0, attacker["equipped_items"]["weapon"].get("durability", 100) - 2
        )
        battle["entities"][attacker["uid"]]["equipped_items"] = attacker["equipped_items"]
        if attacker["equipped_items"]["weapon"]["durability"] <= 50:
            msg += f"\n⚠️ Vũ khí sắp hỏng! ({attacker['equipped_items']['weapon']['durability']} độ bền)"
    if is_player and chosen_skill and chosen_skill.get("weapon_type") == "revolver":
        attacker["c_ammo"] -= 1
        battle["entities"][attacker["uid"]]["c_ammo"] = attacker["c_ammo"]

    return msg

@tree.command(name="equip_skill", description="Trang bị kỹ năng đã học vào một slot kỹ năng.")
@app_commands.describe(skill="Tên kỹ năng", slot="Số slot (1 đến 4)")
async def equip_skill(interaction: discord.Interaction, skill: str, slot: int):
    user_id = str(interaction.user.id)
    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa tạo nhân vật.", ephemeral=True)
        return

    p = players[user_id]

    if skill not in p.get("owned_skills", []):
        await interaction.response.send_message("❌ Bạn chưa học kỹ năng này.", ephemeral=True)
        return

    if slot < 1 or slot > 4:
        await interaction.response.send_message("❌ Slot không hợp lệ. Vui lòng chọn từ 1 đến 4.", ephemeral=True)
        return

    if "equipped_skills" not in p or not isinstance(p["equipped_skills"], list):
        p["equipped_skills"] = [None] * 4

    p["equipped_skills"][slot - 1] = skill
    save_players()  # nếu bạn có hàm lưu

    await interaction.response.send_message(f"✅ Đã trang bị kỹ năng **{skill}** vào slot {slot}", ephemeral=True)

@tree.command(name="unequip_skill", description="Gỡ kỹ năng ra khỏi một slot kỹ năng.")
@app_commands.describe(slot="Số slot muốn gỡ (1 đến 4)")
async def unequip_skill(interaction: discord.Interaction, slot: int):
    user_id = str(interaction.user.id)
    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa tạo nhân vật.", ephemeral=True)
        return

    p = players[user_id]

    if slot < 1 or slot > 4:
        await interaction.response.send_message("❌ Slot không hợp lệ. Vui lòng chọn từ 1 đến 4.", ephemeral=True)
        return

    if "equipped_skills" not in p or not isinstance(p["equipped_skills"], list):
        p["equipped_skills"] = [None] * 4

    if p["equipped_skills"][slot - 1] is None:
        await interaction.response.send_message(f"⚠️ Slot {slot} hiện không có kỹ năng nào.", ephemeral=True)
        return

    removed_skill = p["equipped_skills"][slot - 1]
    p["equipped_skills"][slot - 1] = None
    save_players()

    await interaction.response.send_message(f"🗑️ Đã gỡ kỹ năng **{removed_skill}** khỏi slot {slot}.", ephemeral=True)


def calculate_damage_reduction(defense, penetration=0, K=2000):
    effective_def = max(0, defense - penetration)
    return effective_def / (effective_def + K)

from discord.ui import UserSelect

class RSkillButtonView(View):
    def __init__(self, player, boss, boss_type, interaction):
        super().__init__(timeout=60)
        self.player = player
        self.boss = boss
        self.boss_type = boss_type
        self.interaction = interaction
        uid = str(interaction.user.id)

        equipped_skills = player.get("equipped_skills", [None]*4)
        for i, skill_key in enumerate(equipped_skills):
            label = f"Kỹ năng {i+1}"
            if skill_key:
                label = skills_data.get(skill_key, {}).get("name", f"Kỹ năng {i+1}")
            self.add_item(RSkillButton(label=label, slot=i+1, view=self))
        self.add_item(ViewBossButton(view=self))

class RSkillButton(Button):
    def __init__(self, label, slot, view):
        super().__init__(label=label, style=discord.ButtonStyle.primary)
        self.slot = slot
        self.view_ref = view

    async def callback(self, interaction: discord.Interaction):
        if interaction.user != self.view_ref.interaction.user:
            await interaction.response.send_message("❗ Bạn không phải người đã gọi lệnh.", ephemeral=True)
            return

        skill_key = self.view_ref.player.get("equipped_skills", [None]*4)[self.slot - 1]
        skill = skills_data.get(skill_key)
        
        # Nếu là kỹ năng hỗ trợ có target → gọi UserSelectMenu
        if skill and skill["type"] == "support" and skill.get("has_target"):
            view = UserTargetView(
                skill_slot=self.slot,
                player=self.view_ref.player,
                boss=self.view_ref.boss,
                boss_type=self.view_ref.boss_type,
                source_interaction=interaction
            )
            await interaction.response.send_message("🎯 Chọn người chơi nhận hiệu ứng:", view=view, ephemeral=True)
        else:
            uid = str(interaction.user.id)
            player = self.view_ref.player
            boss_type = self.view_ref.boss_type

            # Lấy lại boss hiện tại theo boss_type
            if boss_type == "dummy":
                boss = self.view_ref.boss  # Giữ nguyên dummy đã được khởi tạo
            elif boss_type == "normal":
                boss = boss_active
            elif boss_type == "ultimate":
                boss = ultimate_boss_active
            elif boss_type == "godlike":
                team_id = player.get("team_id")
                boss = battles.get(f"team_{team_id}_boss", {}).get("boss") if team_id else None
            else:
                boss = None

            if not boss:
                await interaction.response.send_message("❌ Không có boss nào đang tồn tại.", ephemeral=True)
                return

            await handle_skill_use(
                interaction,
                slot=self.slot,
                player=player,
                boss=boss,
                boss_type=boss_type,
                target_user=None
            )

class ViewBossButton(Button):
    def __init__(self, view):
        super().__init__(label="👁️ Xem Boss", style=discord.ButtonStyle.secondary)
        self.view_ref = view

    async def callback(self, interaction: discord.Interaction):
        if interaction.user != self.view_ref.interaction.user:
            await interaction.response.send_message("❗ Bạn không phải người đã gọi lệnh.", ephemeral=True)
            return

        player = self.view_ref.player
        boss_type = self.view_ref.boss_type
        uid = str(interaction.user.id)

        # Lấy boss tương ứng
        if boss_type == "dummy":
            boss = self.view_ref.boss
        elif boss_type == "normal":
            boss = boss_active
        elif boss_type == "ultimate":
            boss = ultimate_boss_active
        elif boss_type == "godlike":
            team_id = player.get("team_id")
            boss = battles.get(f"team_{team_id}_boss", {}).get("boss") if team_id else None
        else:
            boss = None


        if not boss:
            await interaction.response.send_message("❗ Không tìm thấy boss.", ephemeral=True)
            return

        base_str = boss.get("str", 0)
        base_dex = boss.get("dex", 0)
        base_int = boss.get("int", 0)
        base_vit = boss.get("vit", 0)
        total_stats = base_str + base_dex + base_int + base_vit
        level = total_stats
        max_hp = boss.get("max_hp", 1)
        current_hp = boss.get("current_hp", 0)
        percent_hp = int((current_hp / max_hp) * 100) if max_hp > 0 else 0
        msg = f"👹 **{boss['name']}** — {percent_hp}% HP còn lại, cấp {level}\n"
        msg += f"🟥 Sức mạnh {classify_stat_portion(base_str, total_stats)}\n"
        msg += f"🟦 Trí tuệ {classify_stat_portion(base_int, total_stats)}\n"
        msg += f"🟩 Nhanh nhẹn {classify_stat_portion(base_dex, total_stats)}\n"
        msg += f"🟨 Thể lực {classify_stat_portion(base_vit, total_stats)}\n"

        if boss.get("hit_by"):
            msg += "\n📊 **Top người chơi gây sát thương:**\n"
            sorted_damagers = sorted(boss["hit_by"].items(), key=lambda x: x[1], reverse=True)
            for i, (uid, dmg) in enumerate(sorted_damagers[:10], 1):
                player_name = players.get(str(uid), {}).get("name", f"<@{uid}>")
                msg += f"{i}. {player_name}: {dmg} sát thương\n"
        else:
            msg += "\n⚠️ Chưa ai tấn công boss này."

        await interaction.response.send_message(msg, ephemeral=True)

class UserTargetSelect(UserSelect):
    def __init__(self, parent_view):
        self.parent_view = parent_view
        super().__init__(placeholder="🔍 Chọn người chơi...", min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user != self.parent_view.source_interaction.user:
            await interaction.response.send_message("❗ Bạn không phải người thực hiện thao tác này.", ephemeral=True)
            return

        target_user = self.values[0]

        player = self.parent_view.player
        boss_type = self.parent_view.boss_type
        uid = str(interaction.user.id)

        if boss_type == "dummy":
            boss = self.parent_view.boss
        elif boss_type == "normal":
            boss = boss_active
        elif boss_type == "ultimate":
            boss = ultimate_boss_active
        elif boss_type == "godlike":
            team_id = player.get("team_id")
            boss = battles.get(f"team_{team_id}_boss", {}).get("boss") if team_id else None
        else:
            boss = None


        if not boss:
            await interaction.response.send_message("❌ Không có boss nào đang tồn tại.", ephemeral=True)
            return

        await handle_skill_use(
            interaction,
            slot=self.parent_view.skill_slot,
            player=player,
            boss=boss,
            boss_type=boss_type,
            target_user=target_user
        )

        self.parent_view.stop()

class UserTargetView(View):
    def __init__(self, skill_slot, player, boss, boss_type, source_interaction):
        super().__init__(timeout=30)
        self.skill_slot = skill_slot
        self.player = player
        self.boss = boss
        self.boss_type = boss_type
        self.source_interaction = source_interaction

        self.add_item(UserTargetSelect(self))

@tree.command(name="skill", description="Dùng kỹ năng trong trận đấu hoặc đánh boss.")
@app_commands.describe(boss_type="Loại boss (normal, ultimate hoặc godlike)")
async def skill(interaction: discord.Interaction, boss_type: str = "normal"):
    uid = str(interaction.user.id)
    player = players.get(uid)

    if not player:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    boss = None

    if boss_type == "normal":
        boss = boss_active
    elif boss_type == "ultimate":
        boss = ultimate_boss_active
    elif boss_type == "godlike":
        team_id = player.get("team_id")
        if not team_id:
            await interaction.response.send_message("❗ Bạn cần ở trong tổ đội để chiến đấu với boss thần thoại.", ephemeral=True)
            return
        team_boss_key = f"team_{team_id}_boss"
        if team_boss_key in battles:
            boss = battles[team_boss_key]
        else:
            await interaction.response.send_message("❗ Tổ đội của bạn không có boss thần thoại nào đang hoạt động.", ephemeral=True)
            return
    elif boss_type == "dummy":
        boss = {
            "name": "Bù Nhìn Tập Luyện",
            "current_hp": 99999999,
            "max_hp": 99999999,
            "phys_def": 0,
            "magic_def": 0,
            "effect_res": 0,
            "magic_barrier": 0,
            "active_buffs": [],
            "hit_by": {},
            "hp_by": {},
            "battle_tower": False
        }
    else:
        await interaction.response.send_message("❌ Loại boss không hợp lệ. Dùng `normal`, `ultimate` hoặc `godlike`.", ephemeral=True)
        return

    # 🔷 Gửi thông tin kỹ năng
    embed = discord.Embed(
        title="🎯 Kỹ Năng Hiện Có",
        description="Bấm vào nút bên dưới để sử dụng kỹ năng.",
        color=discord.Color.blurple()
    )
    
    equipped_skills = player.get("equipped_skills", [None]*4)
    for i, skill_key in enumerate(equipped_skills):
        if skill_key:
            skill = skills_data.get(skill_key, {})
            name = skill.get("name", f"Kỹ năng {i+1}")
            desc = skill.get("desc", "Không có mô tả.")
            embed.add_field(
                name=f"#{i+1} - {name}",
                value=desc,
                inline=False
            )
        else:
            embed.add_field(
                name=f"#{i+1} - (Chưa có)",
                value="⚠️ Chưa trang bị kỹ năng.",
                inline=False
            )

    view = RSkillButtonView(player, boss, boss_type, interaction)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


    
@tree.command(name="dismantle", description="Phân giải trang bị thành vàng")
@app_commands.describe(
    index="Chỉ số vật phẩm trong kho (số thứ tự). Bỏ qua nếu dùng dismantle_all.",
    dismantle_all="Phân giải tất cả trang bị theo phẩm và chưa giám định (vd: common, rare, epic...)"
)
async def dismantle(interaction: discord.Interaction, index: int = None, dismantle_all: str = None):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    player = players[uid]

    if dismantle_all:
        rarity = dismantle_all.lower()
        inventory = player.get("inventory", [])
        dismantled = 0
        total_gold = 0
        dismantled_items = []

        for i in reversed(range(len(inventory))):  # duyệt ngược để tránh lỗi khi xóa
            item = inventory[i]
            if item.get("type") == "equip" and item.get("identify_count", 0) == 0 and item.get("rarity", "").lower() == rarity:
                gold, _ = dismantle_equipment(player, i)
                total_gold += gold
                dismantled += 1
                dismantled_items.append(f"`{item.get('name', 'Vật phẩm')}`")

        save_players()

        if dismantled == 0:
            await interaction.response.send_message(f"❗ Không tìm thấy trang bị chưa giám định có phẩm chất `{rarity}`.", ephemeral=True)
        else:
            await interaction.response.send_message(
                f"🛠️ Đã phân giải {dismantled} trang bị (chưa giám định) có phẩm chất `{rarity}`.\n"
                f"💰 Nhận được tổng cộng {total_gold} vàng.", ephemeral=True)
        return

    # Nếu chỉ phân giải 1 món theo index
    if index is not None:
        gold, msg = dismantle_equipment(player, index)
        save_players()
        await interaction.response.send_message(msg, ephemeral=True)
    else:
        await interaction.response.send_message("❗ Bạn phải cung cấp `index` hoặc `dismantle_all`.", ephemeral=True)


@tree.command(name="status", description="Xem trạng thái hiện tại của bạn")
async def status(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    attr = calculate_attributes(p)

    current_hp = p.get('hp', attr['max_hp'])
    current_mana = p.get("mana", attr["mana"])
    current_stamina = p.get("stamina", attr["stamina"])

    # Nếu đang đánh boss thường
    if boss_active and uid in boss_active.get("hp_by", {}):
        current_hp = boss_active["hp_by"][uid]

    # Nếu đang đánh ultimate boss
    if ultimate_boss_active and uid in ultimate_boss_active.get("hp_by", {}):
        current_hp = ultimate_boss_active["hp_by"][uid]

    # Nếu đang PvP
    for b in battles.values():
        if uid in b.get("hp", {}):
            current_hp = b["hp"][uid]

    msg = (
        f"📊 **Trạng thái hiện tại của {p['name']}**:\n"
        f"❤️ HP: {current_hp} / {attr['max_hp']}\n"
        f"🧠 Mana: {current_mana} / {attr['mana']}\n"
        f"💪 Stamina: {current_stamina} / {attr['stamina']}"
    )

    # Hiển thị kỹ năng đã trang bị
    equipped = p.get("equipped_skills", [None] * 4)
    msg += "\n\n🧠 **Kỹ năng đã trang bị:**\n"
    for i, sk in enumerate(equipped, start=1):
        if sk:
            msg += f"- Slot {i}: {skills_data[sk]['name']}\n"
        else:
            msg += f"- Slot {i}: (Trống)\n"

    # Hiển thị buff đang hoạt động
    active_buffs = p.get("active_buffs", [])
    if active_buffs:
        msg += "\n✨ **Buff đang hoạt động:**\n"
        for buff in active_buffs:
            amount = f"{buff['amount']}%" if buff.get("is_percent") else str(buff["amount"])
            msg += f"- {buff['stat']}: +{amount} ({buff['duration']} lượt còn lại)\n"
    else:
        msg += "\n✨ **Buff đang hoạt động:** Không có"

    # ================= 🐾 Trạng thái Đồng Hành =================
    companion_info = p.get("battle_companion")
    if companion_info:
        comp = companion_info.get("data")
        if comp:
            comp_stats = calculate_companion_full_stats(comp)
            comp_hp = comp.get("hp", comp_stats["max_hp"])
            comp_mana = comp.get("mana", comp_stats["mana"])
            comp_stamina = comp.get("stamina", comp_stats["stamina"])

            msg += f"\n\n🐾 **Đồng hành: {comp['name']}**\n"
            msg += f"❤️ HP: {comp_hp} / {comp_stats['max_hp']}\n"
            msg += f"🧠 Mana: {comp_mana} / {comp_stats['mana']}\n"
            msg += f"💪 Stamina: {comp_stamina} / {comp_stats['stamina']}\n"

            if comp.get("active_buffs"):
                msg += f"✨ Buff: \n"
                for buff in comp["active_buffs"]:
                    amount = f"{buff['amount']}%" if buff.get("is_percent") else str(buff["amount"])
                    msg += f"- {buff['stat']}: +{amount} ({buff['duration']} lượt còn lại)\n"
            else:
                msg += f"✨ Buff: Không có\n"

    try:
        await interaction.response.send_message(msg, ephemeral=True)
    except discord.NotFound:
        try:
            await interaction.followup.send(msg, ephemeral=True)
        except Exception as e:
            print(f"[LỖI FOLLOWUP]: {e}")

@tree.command(name="boss", description="Xem thông tin boss hiện tại")
async def boss(interaction: discord.Interaction):
    global boss_active
    if not boss_active:
        await interaction.response.send_message("❗ Hiện không có boss nào đang hoạt động.", ephemeral=True)
        return

    base_str = boss_active.get("str", 0)
    base_dex = boss_active.get("dex", 0)
    base_int = boss_active.get("int", 0)
    base_vit = boss_active.get("vit", 0)
    total_stats = base_str + base_dex + base_int + base_vit
    level = total_stats
    msg = f"👹 **{boss_active['name']}** — {boss_active['current_hp']} / {boss_active['max_hp']} HP, cấp {level}\n"

    msg += f"🟥 Sức mạnh {classify_stat_portion(base_str, total_stats)}\n"
    msg += f"🟦 Trí tuệ {classify_stat_portion(base_int, total_stats)}\n"
    msg += f"🟩 Nhanh nhẹn {classify_stat_portion(base_dex, total_stats)}\n"
    msg += f"🟨 Thể lực {classify_stat_portion(base_vit, total_stats)}\n"
    if boss_active.get("hit_by"):
        msg += "\n📊 **Top người chơi gây sát thương:**\n"
        sorted_damagers = sorted(boss_active["hit_by"].items(), key=lambda x: x[1], reverse=True)
        for i, (uid, dmg) in enumerate(sorted_damagers[:10], 1):  # top 10
            player_name = players.get(str(uid), {}).get("name", f"<@{uid}>")
            msg += f"{i}. {player_name}: {dmg} sát thương\n"
    else:
        msg += "\n⚠️ Chưa ai tấn công boss này."

    await interaction.response.send_message(msg)

def classify_stat_portion(stat_value, total):
    if total == 0:
        return "không rõ"
    portion = stat_value / total
    if portion >= 0.4:
        return "rất mạnh"
    elif portion >= 0.3:
        return "tốt"
    elif portion >= 0.2:
        return "trung bình"
    else:
        return "yếu"

@tree.command(name="inventory", description="Xem kho đồ của bạn (hỗ trợ phân trang)")
@app_commands.describe(page="Số trang muốn xem (mỗi trang tối đa 25 món)")
async def inventory(interaction: discord.Interaction, page: int = 1):
    await interaction.response.defer(ephemeral=True)
    uid = str(interaction.user.id)

    if uid not in players:
        await interaction.followup.send("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    inv = players[uid].get("inventory", [])
    if not inv:
        await interaction.followup.send("🎒 Kho đồ trống.", ephemeral=True)
        return

    items_per_page = 25
    max_page = (len(inv) + items_per_page - 1) // items_per_page

    if page < 1 or page > max_page:
        await interaction.followup.send(f"❗ Trang không hợp lệ. Chỉ có từ 1 đến {max_page}.", ephemeral=True)
        return

    from collections import defaultdict
    seen_stackables = set()
    stackable_counts = defaultdict(int)
    display_items = []

    # Gộp vật phẩm stackable nhưng giữ đúng thứ tự
    for item in inv:
        if item.get("type") == "equip":
            display_items.append(item)
        else:
            key = item.get("item_id") or item.get("name")
            if key in seen_stackables:
                continue
            seen_stackables.add(key)
            total = sum(i.get("amount", 1) for i in inv if (i.get("item_id") or i.get("name")) == key and i.get("type") != "equip")
            display_items.append({
                "type": "stacked",
                "item_id": key,
                "amount": total
            })

    # Phân trang
    start_index = (page - 1) * items_per_page
    end_index = start_index + items_per_page
    page_items = display_items[start_index:end_index]

    embed = discord.Embed(
        title=f"🎒 Kho đồ của bạn — Trang {page}/{max_page}",
        color=discord.Color.green()
    )

    for i, item in enumerate(page_items, start=start_index):
        item_text = format_equipment(item)
        embed.add_field(name=f"Slot `{i}`", value=item_text, inline=False)

    embed.set_footer(text="Dùng /inspect index để xem chi tiết hoặc /identify index để giám định nếu có cuộn.")
    class SortInventoryView(discord.ui.View):
        def __init__(self):
            super().__init__(timeout=60)

        @discord.ui.button(label="📦 Sắp xếp", style=discord.ButtonStyle.primary)
        async def sort_inventory(self, interaction2: discord.Interaction, button: discord.ui.Button):
            if interaction2.user.id != interaction.user.id:
                await interaction2.response.send_message("⛔ Không phải bạn.", ephemeral=True)
                return

            # Sắp xếp lại inventory: trang bị lên đầu, còn lại theo tên
            equips = [item for item in inv if item.get("type") == "equip"]
            others = [item for item in inv if item.get("type") != "equip"]
            others.sort(key=lambda x: x.get("name") or ITEMS_DATA.get(x.get("item_id"), {}).get("name", x.get("item_id", "")))

            players[uid]["inventory"] = equips + others
            save_players()

            await interaction2.response.send_message("✅ Đã sắp xếp lại kho đồ của bạn.", ephemeral=True)

    await interaction.followup.send(embed=embed, ephemeral=True, view=SortInventoryView())

@tree.command(name="forgetskill", description="Quên kỹ năng đã học (chủ động hoặc bị động)")
@app_commands.describe(skill_id="ID kỹ năng muốn quên (xem bằng lệnh /skills)")
async def forgetskill(interaction: discord.Interaction, skill_id: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    skill_id = skill_id.strip()
    equipped_weapon = p.get("equipped", {}).get("weapon")
    if equipped_weapon:
        weapon_id = equipped_weapon.get("item_id")
        weapon_data = EQUIPMENT_LIBRARY.get(weapon_id)
        if weapon_data and weapon_data.get("unique_skill_id") == skill_id:
            await interaction.response.send_message("❗ Đây là kỹ năng đặc biệt từ vũ khí đang trang bị. Không thể quên.", ephemeral=True)
            return
    if skill_id in p.get("owned_skills", []):
        # Chủ động: xóa khỏi danh sách học và bỏ trang bị nếu có
        p["owned_skills"].remove(skill_id)
        equipped = p.get("equipped_skills", [None] * 4)
        p["equipped_skills"] = [s if s != skill_id else None for s in equipped]
        await interaction.response.send_message(f"❌ Đã quên kỹ năng chủ động: `{skill_id}`", ephemeral=True)
        return

    if skill_id in p.get("passive_skills", {}):
        # Bị động: xóa và mất level
        del p["passive_skills"][skill_id]
        await interaction.response.send_message(f"❌ Đã quên kỹ năng bị động: `{skill_id}`", ephemeral=True)
        return

    await interaction.response.send_message("❗ Bạn chưa học kỹ năng này.", ephemeral=True)

@tree.command(name="gamble", description="Cược một lượng vàng và nhận lại ngẫu nhiên từ 1% đến 200%")
@app_commands.describe(amount="Số vàng muốn cược")
async def gamble(interaction: discord.Interaction, amount: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    if amount <= 0:
        await interaction.response.send_message("❗ Số vàng cược phải lớn hơn 0.", ephemeral=True)
        return

    p = players[uid]
    if p.get("gold", 0) < amount:
        await interaction.response.send_message("❗ Bạn không có đủ vàng để cược.", ephemeral=True)
        return

    # Trừ vàng cược
    p["gold"] -= amount

    # Tính phần trăm trả lại: từ 1% đến 200%
    percent = random.randint(1, 200)
    reward = int(amount * percent / 100)
    p["gold"] += reward

    emoji = "💰" if reward > amount else "😓" if reward < amount else "😐"
    msg = (
        f"{emoji} Bạn đã cược **{amount} vàng**...\n"
        f"🎲 Nhận lại {percent}% => **{reward} vàng!**\n"
        f"{'📈 Lời to!' if reward > amount else '📉 Lỗ rồi!' if reward < amount else '⚖️ Hòa vốn!'}"
    )

    save_players()
    await interaction.response.send_message(msg, ephemeral=True)


with open("items.json", "r", encoding="utf-8") as f:
    ITEMS_DATA = json.load(f)

@tree.command(name="shop", description="Xem cửa hàng và mua vật phẩm")
@app_commands.describe(item_id="ID vật phẩm muốn mua", quantity="Số lượng muốn mua")
async def shop(interaction: discord.Interaction, item_id: str = None, quantity: int = 1):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    if item_id is None:
        msg = "🛒 **Cửa hàng vật phẩm:**\n"
        for key, item in ITEMS_DATA.items():
            if "price" not in item:
                continue  # Bỏ qua nếu item không có giá
            currency = "💎" if item.get("gem") else "💰"
            price = item["price"]
            msg += f"🔹 `{key}` - {item['name']}: {item['desc']} ({currency} {price})\n"
        msg += "\nDùng `/shop item_id=<id> quantity=<số>` để mua."
        await interaction.response.send_message(msg, ephemeral=True)
        return

    if item_id not in ITEMS_DATA:
        await interaction.response.send_message("❗ Vật phẩm không tồn tại.", ephemeral=True)
        return

    item = ITEMS_DATA[item_id]

    if "price" not in item:
        await interaction.response.send_message("❗ Vật phẩm này không thể mua được.", ephemeral=True)
        return

    total_cost = item["price"] * quantity
    is_gem_item = item.get("gem", False)

    if is_gem_item:
        if players[uid].get("gem", 0) < total_cost:
            await interaction.response.send_message(f"❌ Bạn không đủ 💎 Crystal. Cần {total_cost}.", ephemeral=True)
            return
    else:
        if players[uid]["gold"] < total_cost:
            await interaction.response.send_message(f"❌ Bạn không đủ 💰 vàng. Cần {total_cost} vàng.", ephemeral=True)
            return

    # Xử lý thêm vào inventory
    if item["type"] == "equip":
        msg = ""
        for _ in range(quantity):
            new_equipment = {
                "type": "equip",
                "item_id": item_id,
                "rarity": "uncommon",
                "power": 2,
                "identify_count": 1,
                "unlocked": True,
                "level": 0,
                "bonus": {
                    "str": 5,
                    "dex": 5,
                    "int": 5,
                    "vit": 5,
                    "lck": 5,
                    "sen": 5
                }
            }
            msg += give_equipment(players, uid, new_equipment) + "\n"
    else:
        from rpgbotequipment import give_item
        msg = give_item(players, uid, item_id, quantity)

    # Trừ tiền
    if is_gem_item:
        players[uid]["gem"] -= total_cost
    else:
        players[uid]["gold"] -= total_cost

    save_players()
    await interaction.response.send_message(
        f"✅ Đã mua {quantity}x {item['name']} với giá {total_cost} {'💎 Crystal' if is_gem_item else '💰 vàng'}.\n{msg}",
        ephemeral=True
    )

@tree.command(name="ultimateboss", description="Xem thông tin Ultimate Boss hiện tại")
async def ultimateboss(interaction: discord.Interaction):
    global ultimate_boss_active
    if not ultimate_boss_active:
        await interaction.response.send_message("❗ Hiện không có Ultimate Boss nào đang hoạt động.", ephemeral=True)
        return
    
    base_str = ultimate_boss_active.get("str", 0)
    base_dex = ultimate_boss_active.get("dex", 0)
    base_int = ultimate_boss_active.get("int", 0)
    base_vit = ultimate_boss_active.get("vit", 0)
    total_stats = base_str + base_dex + base_int + base_vit
    msg = f"👹 **ULTIMATE BOSS {ultimate_boss_active['name']}** — {ultimate_boss_active['current_hp']} / {ultimate_boss_active['max_hp']} HP, cấp {total_stats}\n"
    
    msg += f"🟥 Sức mạnh {classify_stat_portion(base_str, total_stats)}\n"
    msg += f"🟦 Trí tuệ {classify_stat_portion(base_int, total_stats)}\n"
    msg += f"🟩 Nhanh nhẹn {classify_stat_portion(base_dex, total_stats)}\n"
    msg += f"🟨 Thể lực {classify_stat_portion(base_vit, total_stats)}\n"
    if ultimate_boss_active.get("hit_by"):
        msg += "\n📊 **Top người chơi gây sát thương:**\n"
        sorted_damagers = sorted(ultimate_boss_active["hit_by"].items(), key=lambda x: x[1], reverse=True)
        for i, (uid, dmg) in enumerate(sorted_damagers[:10], 1):
            player_name = players.get(str(uid), {}).get("name", f"<@{uid}>")
            msg += f"{i}. {player_name}: {dmg} sát thương\n"
    else:
        msg += "\n⚠️ Chưa ai tấn công boss này."

    await interaction.response.send_message(msg)


@tree.command(name="useitem", description="Dùng vật phẩm trong trận đấu hoặc đánh boss")
@app_commands.describe(index="Vị trí vật phẩm trong kho (số thứ tự)")
async def useitem(interaction: discord.Interaction, index: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    inv = p.get("inventory", [])
    if not (0 <= index < len(inv)):
        await interaction.response.send_message("❗ Vị trí không hợp lệ.", ephemeral=True)
        return

    item = inv[index]
    if item.get("type") != "consumable":
        await interaction.response.send_message("❗ Đây không phải là vật phẩm tiêu dùng.", ephemeral=True)
        return

    item_id = item.get("item_id")
    item_data = ITEMS_DATA.get(item_id)

    if not item_data:
        await interaction.response.send_message("❗ Không tìm thấy dữ liệu vật phẩm.", ephemeral=True)
        return

    effect = item_data.get("effect")
    amount = item.get("amount", 1)
    attr = calculate_attributes(p)
    msg = ""

    # ======== 💀 PvE - Boss =========
    if boss_active and uid in boss_active.get("hp_by", {}) and boss_active["hp_by"][uid] > 0:
        if effect == "heal":
            boss_active["hp_by"][uid] = min(attr["max_hp"], boss_active["hp_by"][uid] + amount)
            msg = f"💊 Bạn đã dùng **{item['name']}** và hồi {amount} HP."
        elif effect == "mana":
            p["mana"] = min(attr["mana"], p["mana"] + amount)
            msg = f"🔮 Bạn đã hồi {amount} mana."
        elif effect == "stamina":
            p["stamina"] = min(attr["stamina"], p["stamina"] + amount)
            msg = f"💪 Bạn đã hồi {amount} stamina."
        elif effect == "buff_patk":
            p.setdefault("temp_buff", {})["patk_mul"] = amount
            msg = f"📈 Bạn tăng {int((amount - 1) * 100)}% sát thương vật lý trong lượt này."
        else:
            await interaction.response.send_message("❌ Vật phẩm này không thể dùng trong trận đánh boss.", ephemeral=True)
            return

        if item["amount"] > 1:
            item["amount"] -= 1
        else:
            del inv[index]

        msg += boss_counter_attack(uid)
        p["stamina"] = min(attr["stamina"], p.get("stamina", attr["stamina"]) + 30)
        save_players()
        await interaction.response.send_message(msg)
        return

    # ======== 📦 Ngoài chiến đấu =========
    if effect == "respec":
        # Không cho dùng nếu đang chiến đấu
        for battle in battles.values():
            if uid in battle["players"]:
                await interaction.response.send_message("❌ Không thể dùng Vé Trùng Sinh trong chiến đấu.", ephemeral=True)
                return
        if boss_active and uid in boss_active.get("hp_by", {}) and boss_active["hp_by"][uid] > 0:
            await interaction.response.send_message("❌ Không thể dùng Vé Trùng Sinh trong trận đánh boss.", ephemeral=True)
            return

        # Reset điểm thuộc tính
        p["unspent_points"] = p["level"] * 3 + 30
        p["str"] = p["dex"] = p["vit"] = p["int"] = p["sen"] = p["lck"] = 0
        msg = "🔁 Bạn đã dùng **Vé Trùng Sinh** và có thể phân phối lại điểm thuộc tính."

    elif effect == "random_weapon":
        for battle in battles.values():
            if uid in battle["players"]:
                await interaction.response.send_message("❌ Không thể mở Hộp Vũ Khí trong chiến đấu.", ephemeral=True)
                return
        if boss_active and uid in boss_active.get("hp_by", {}) and boss_active["hp_by"][uid] > 0:
            await interaction.response.send_message("❌ Không thể mở Hộp Vũ Khí trong trận đánh boss.", ephemeral=True)
            return

        class_weapon_map = {
            "warrior": ["axe", "greatsword", "sword"],
            "paladin": ["shield", "sword", "greatsword"],
            "mage": ["staff"],
            "rogue": ["bow", "crossbow", "dagger", "sword"],
            "pathfinder": ["dagger", "bow", "crossbow"],
            "oracle": ["staff", "book"],
            "archer": ["bow", "crossbow"],
            "wuxia": ["sword", "blade", "greatsword", "spear"],
            "xianxia": ["staff", "bow", "sword"],
            "jiangwu": ["spear", "sword", "blade"],
            "dancer": ["sword", "blade", "chakram"],
            "hunter": ["bow", "crossbow", "revolver"],
            "cleric": ["book", "pendant"]
        }

        player_class = p.get("class", "").lower()
        if player_class not in class_weapon_map:
            await interaction.response.send_message("❗ Lớp nhân vật của bạn không hợp lệ hoặc chưa được chọn.", ephemeral=True)
            return

        allowed_types = class_weapon_map[player_class]
        valid_ids = [
            eid for eid, data in EQUIPMENT_LIBRARY.items()
            if data.get("slot") == "weapon" and data.get("weapon_type") in allowed_types
        ]

        if not valid_ids:
            await interaction.response.send_message("❗ Không có vũ khí phù hợp với class của bạn.", ephemeral=True)
            return

        # Bước 1: chọn phẩm chất trước
        rarity_weights_base = {
            "common": 47,
            "uncommon": 25,
            "rare": 19,
            "epic": 8,
            "legendary": 1
        }
        chosen_rarity = random.choices(
            list(rarity_weights_base.keys()),
            weights=list(rarity_weights_base.values()),
            k=1
        )[0]

        # Bước 2: lọc các vũ khí phù hợp class và có rarity đã chọn
        filtered_ids = [
            eid for eid in valid_ids
            if EQUIPMENT_LIBRARY[eid].get("rarity_weights", {}).get(chosen_rarity, 0) > 0
        ]

        if not filtered_ids:
            await interaction.response.send_message(f"❗ Không có vũ khí {chosen_rarity} phù hợp với class của bạn.", ephemeral=True)
            return

        # Bước 3: chọn ngẫu nhiên từ filtered_ids, có thể cân nhắc lại trọng số nếu muốn
        chosen_id = random.choice(filtered_ids)

        # Bước 4: tạo item với phẩm chất đã chọn
        power = {
            "common": 1,
            "uncommon": 2,
            "rare": 3,
            "epic": 4,
            "legendary": 5
        }[chosen_rarity]

        new_item = {
            "type": "equip",
            "item_id": chosen_id,
            "rarity": chosen_rarity,
            "power": power,
            "identified": False,
            "unlocked": True,
            "level": 0,
            "bonus": {}
        }
        p.setdefault("inventory", []).append(new_item)

        msg = f"🎁 Bạn đã mở **{item.get('name', 'Hộp Vũ Khí')}** và nhận được: `{chosen_id}` ({chosen_rarity.capitalize()}, chưa giám định)."
    elif effect == "training_class":
        msg = pplayer_gain_exp(p, 200000)

    elif effect.startswith("perm_"):
        stat = effect.replace("perm_", "")
        if stat in ["str", "dex", "int", "vit", "lck", "sen"]:
            old_value = p.get(stat, 0)
            p[stat] = old_value + 2 * amount
            msg = f"🧪 Bạn đã dùng **{item_data['name']}** và tăng vĩnh viễn **{2 * amount}** điểm `{EFFECT_LABELS_VI.get(stat)}`."
        else:
            await interaction.response.send_message("❗ Hiệu ứng tăng chỉ số không hợp lệ.", ephemeral=True)
            return
    else:
        await interaction.response.send_message("❗ Hiệu ứng vật phẩm không hợp lệ hoặc chưa được hỗ trợ.", ephemeral=True)
        return


    # Trừ vật phẩm
    if item.get("amount", 1) > 1:
        item["amount"] -= 1
    else:
        del inv[index]

    save_players()
    await interaction.response.send_message(msg, ephemeral=True)

@tree.command(name="enchant", description="Dùng cuộn phép để cường hóa một trang bị")
@app_commands.describe(index="Chỉ số vật phẩm trong kho (số thứ tự)")
async def enchant(interaction: discord.Interaction, index: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    player = players[uid]
    inv = player.get("inventory", [])

    if not (0 <= index < len(inv)):
        await interaction.response.send_message("❗ Vị trí vật phẩm không hợp lệ.", ephemeral=True)
        return

    item = inv[index]

    if item.get("type") != "equip":
        await interaction.response.send_message("❗ Vật phẩm này không phải trang bị.", ephemeral=True)
        return

    if item.get("locked", False) is True:
        await interaction.response.send_message("🔒 Trang bị đã bị khóa và không thể cường hóa.", ephemeral=True)
        return

    # Tìm cuộn phép cường hóa
    scroll_index = next(
        (i for i, it in enumerate(inv) if it.get("item_id") == "enchant_scroll" and it.get("amount", 0) > 0),
        None
    )

    if scroll_index is None:
        await interaction.response.send_message("❗ Bạn không có cuộn phép cường hóa nào.", ephemeral=True)
        return

    # Mặc định cấp nếu chưa có
    if "level" not in item:
        item["level"] = 0

    level = item["level"]
    if level >= 30:
        await interaction.response.send_message("⚠️ Trang bị đã đạt cấp tối đa (+30).", ephemeral=True)
        return

    import random
    success = random.random() < 0.5

    if success:
        item["level"] += 1
        msg = f"✨ Cường hóa thành công! Trang bị đã đạt cấp +{item['level']}."
    else:
        msg = "💥 Cường hóa thất bại. Trang bị không bị giảm cấp."

    # Trừ cuộn phép
    if inv[scroll_index].get("amount", 1) > 1:
        inv[scroll_index]["amount"] -= 1
    else:
        del inv[scroll_index]

    save_players()
    await interaction.response.send_message(msg, ephemeral=True)

class FullEquipView(ui.View):
    def __init__(self, user_id: str, item_index: int, embed: discord.Embed):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.item_index = item_index
        self.embed = embed

    @ui.button(label="🔍 Giám định", style=discord.ButtonStyle.primary)
    async def identify_callback(self, interaction: discord.Interaction, button: ui.Button):
        uid = str(interaction.user.id)
        if uid != self.user_id:
            await interaction.response.send_message("❗ Bạn không thể giám định vật phẩm của người khác.", ephemeral=True)
            return

        inv = players[uid].get("inventory", [])
        item = inv[self.item_index]

        scroll_index = next((i for i, iitem in enumerate(inv) if iitem.get("item_id") == "appraisal"), None)
        if scroll_index is None:
            await interaction.response.send_message("❗ Bạn không có cuộn giám định.", ephemeral=True)
            return

        identify_count = item.get("identify_count", 0)
        scroll_needed = max(1, identify_count + 1)

        scroll_item = inv[scroll_index]
        if scroll_item.get("amount", 0) < scroll_needed:
            await interaction.response.send_message(
                f"📜 Cần {scroll_needed} cuộn giám định (bạn có {scroll_item.get('amount', 0)}).",
                ephemeral=True
            )
            return

        # Trừ cuộn
        scroll_item["amount"] -= scroll_needed

        stats = calculate_attributes(players[uid])
        result = identify_equipment(players[uid], self.item_index, player_stats=stats)
        if scroll_item["amount"] <= 0:
            inv.pop(scroll_index)

        if result:
            save_players()

            # Gửi lại thông tin trang bị
            embed, view = await build_inspect_embed(uid, index=self.item_index)
            await interaction.response.send_message(
                content=f"🔍 Đã giám định vật phẩm thành công!\n📜 Đã dùng **{scroll_needed}** cuộn giám định.",
                embed=embed,
                view=view,
                ephemeral=True
            )
        else:
            await interaction.response.send_message("❗ Không thể giám định vật phẩm này.", ephemeral=True)


    @ui.button(label="👁️ Công khai", style=discord.ButtonStyle.secondary)
    async def reveal(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.channel.send(embed=self.embed)  # 👁️ Gửi bản public

        # Vô hiệu hoá các nút ở bản ephemeral
        for item in self.children:
            item.disabled = True

        await interaction.edit_original_response(view=self)
    @ui.button(label="🔒 Khóa vật phẩm", style=discord.ButtonStyle.danger, row=1)
    async def lock_item_callback(self, interaction: discord.Interaction, button: ui.Button):
        uid = str(interaction.user.id)
        if uid != self.user_id:
            await interaction.response.send_message("❗ Bạn không thể thao tác với vật phẩm của người khác.", ephemeral=True)
            return

        inv = players[uid].get("inventory", [])
        if not (0 <= self.item_index < len(inv)):
            await interaction.response.send_message("❗ Vật phẩm không tồn tại.", ephemeral=True)
            return

        item = inv[self.item_index]
        if not item.get("unlocked", True):
            await interaction.response.send_message("❗ Vật phẩm đã được khóa rồi.", ephemeral=True)
            return

        # ✅ Hiện xác nhận bằng Modal hoặc chọn menu đơn giản
        confirm_view = ConfirmLockView(self.user_id, self.item_index)
        await interaction.response.send_message("❓ Bạn có chắc chắn muốn **khóa** vật phẩm này không? Hành động này **không thể hoàn tác**.", view=confirm_view, ephemeral=True)

class ConfirmLockView(ui.View):
    def __init__(self, user_id: str, item_index: int):
        super().__init__(timeout=30)
        self.user_id = user_id
        self.item_index = item_index

    @ui.button(label="✅ Xác nhận khóa", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: ui.Button):
        uid = str(interaction.user.id)
        if uid != self.user_id:
            await interaction.response.send_message("❗ Không thể xác nhận thay người khác.", ephemeral=True)
            return

        inv = players[uid].get("inventory", [])
        if not (0 <= self.item_index < len(inv)):
            await interaction.response.send_message("❗ Vật phẩm không tồn tại.", ephemeral=True)
            return

        item = inv[self.item_index]
        item["unlocked"] = False  # 🔒 Khóa vật phẩm
        save_players()

        embed, view = await build_inspect_embed(uid, index=self.item_index)
        await interaction.response.edit_message(
            content="🔒 Vật phẩm đã được **khóa** thành công!",
            embed=embed,
            view=view
        )

    @ui.button(label="❌ Hủy", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.edit_message(content="❎ Đã hủy thao tác khóa vật phẩm.", view=None)


@tree.command(name="inspect", description="Xem thông tin chi tiết vật phẩm trong kho hoặc trang bị đang mặc")
@app_commands.describe(
    index="Chỉ số vật phẩm trong kho (số thứ tự)",
    equip_slot="Vị trí trang bị đang mặc (helmet, armor, ring, weapon...)"
)
async def inspect(interaction: discord.Interaction, index: int = None, equip_slot: str = None):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    embed, view = await build_inspect_embed(uid, index=index, equip_slot=equip_slot)
    if not embed:
        await interaction.response.send_message("❗ Không thể hiển thị vật phẩm.", ephemeral=True)
        return

    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


async def build_inspect_embed(uid: str, index: int = None, equip_slot: str = None) -> tuple[discord.Embed, discord.ui.View]:
    player = players[uid]
    item = None

    if equip_slot:
        equip_data = player.get("equipped_items", {})
        item = equip_data.get(equip_slot.lower())
        if not item:
            return None, None
        item["slot"] = equip_slot.lower()
    elif index is not None:
        inv = player.get("inventory", [])
        if not (0 <= index < len(inv)):
            return None, None
        item = inv[index]
    else:
        return None, None

    if item.get("type") != "equip":
        return None, None

    if "identify_count" not in item:
        item["identify_count"] = 0

    item_id = item.get("item_id", "???")
    equip_info = EQUIPMENT_LIBRARY.get(item_id, {})
    name = equip_info.get("name", item_id)
    rarity = item.get("rarity", "common")
    power = item.get("power", 1)
    bonus = item.get("bonus", {})
    color = RARITY_COLORS_RGB.get(rarity, 0xAAAAAA)
    level = item.get("level", 0)
    stars = f"{level} ⭐" if level > 0 else ""
    title = f"{name} +{power} {stars}".strip()
    vn_rarity = RARITY_COLORS.get(rarity, rarity.capitalize())
    embed = discord.Embed(
        title=title,
        description=f"📦 Độ hiếm: **{vn_rarity}**",
        color=color
    )

    # Thuộc tính chính
    main_stat_text = get_main_attributes_text(item, player["class"])
    if main_stat_text:
        embed.add_field(name="🔧 Thuộc tính chính", value=main_stat_text, inline=False)
    # Nếu là vũ khí, thêm thông tin loại vũ khí và kiểu tấn công
    if equip_info.get("slot") == "weapon":
        weapon_type = equip_info.get("weapon_type", "???")
        attack_type = equip_info.get("attack_type", "physical")
        vn_weapon_type = WEAPON_TYPE_LABELS_VI.get(weapon_type, weapon_type)
        vn_attack_type = "vật lý" if attack_type == "physical" else "phép"

        embed.add_field(
            name="⚔️ Thông tin vũ khí",
            value=f"• Loại vũ khí: **{vn_weapon_type}**\n• Kiểu tấn công: **{vn_attack_type}**",
            inline=False
        )
    identify_count = item["identify_count"]
    if bonus:
        stat_display = ""
        enchant_multiplier = 1 + (level * 0.05)
        for stat, base_value in bonus.items():
            scaled_value = int(base_value * enchant_multiplier)
            stat_name = {
                "str": "💪 Sức mạnh",
                "dex": "🎯 Nhanh nhẹn",
                "int": "🧠 Trí lực",
                "vit": "🛡️ Thể lực",
                "lck": "🍀 May mắn",
                "sen": "🧘 Cảm nhận"
            }.get(stat, stat.upper())

            if level > 0:
                stat_display += f"• {stat_name} +{base_value} ➤ **+{scaled_value}**\n"
            else:
                stat_display += f"• {stat_name} +{base_value}\n"

        embed.add_field(name="✨ Chỉ số cộng thêm", value=stat_display, inline=False)

        embed.set_footer(text=f"🔄 Đã giám định {identify_count} lần.")
    else:
        embed.description += "\n🔒 Chưa giám định. Dùng cuộn giám định để xem chỉ số."
        # 👉 Hiển thị thuộc tính khóa (locked_stats)
    locked_text = ""
    equip_info_locked_stats = equip_info.get("locked_stats", [])
    if equip_info_locked_stats:
        rarity = item.get("rarity", "common")
        multiplier = LOCKED_STAT_MULTIPLIER.get(rarity, 1.0)
        is_unlocked = item.get("unlocked", True)

        stat_counts = {}
        for stat in equip_info_locked_stats:
            stat_counts[stat] = stat_counts.get(stat, 0) + 1

        for stat, count in stat_counts.items():
            label = EFFECT_LABELS_VI.get(stat, stat.upper())
            base_bonus = LOCKED_STAT_TABLE.get(stat, 0)
            total_bonus = int(base_bonus * multiplier * count)
            lock_icon = "🔓" if is_unlocked else "🔒"
            locked_text += f"• {label} +{total_bonus} {lock_icon}\n"

        embed.add_field(name="🔐 Thuộc tính khóa", value=locked_text.strip(), inline=False)
    # Hiển thị độ bền nếu có
    if "durability" in item:
        durability = item["durability"]
        max_durability = calculate_max_durability(equip_info.get("slot"), power)
    else: item["durability"] = calculate_max_durability(equip_info.get("slot"), power)
    embed.description += f"\n🧱 Độ bền: **{durability}/{max_durability}**"
    if index is not None:
        view = FullEquipView(user_id=uid, item_index=index, embed=embed)
    else:
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="👁️ Công khai", style=discord.ButtonStyle.secondary))

    return embed, view



@tree.command(name="passives", description="Xem tất cả kỹ năng bị động đã học")
async def passives(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    passive = p.get("passive_skills", {})
    if not passive:
        await interaction.response.send_message("📭 Bạn chưa học kỹ năng bị động nào.", ephemeral=True)
        return

    entries = []

    # Gộp cả 2 bộ kỹ năng: thường và nâng cao
    all_skills = {**passive_skills, **advance_passives}

    for skill_id, skill_data in all_skills.items():
        if skill_id in passive:
            level = passive[skill_id]
            max_level = skill_data.get("max_level", 10)
            class_label = skill_data.get("class", "Không rõ")
            effects = skill_data.get("effects_per_level", {})
            current_effect = ""

            for stat, val in effects.items():
                scaled = calculate_scaled_effect(val, level)
                label = EFFECT_LABELS_VI.get(stat, stat.upper())
                if "percent" in stat or "bonus" in stat or stat == "effect_res":
                    current_effect += f"• {label}: +{round(scaled, 2)}%\n"
                elif stat == "crit_dmg":
                    current_effect += f"• {label}: x{round(scaled, 2)}\n"
                else:
                    current_effect += f"• {label}: +{int(scaled)}\n"

            entry = (
                f"\n🔹 **{skill_data['name']}** (`{skill_id}`) (Lv {level}/{max_level})\n"
                f"   🧑‍🎓 Class: `{class_label}`\n"
                f"   📖 {skill_data['desc']}\n"
                f"   🧪 Hiệu ứng hiện tại:\n{current_effect.strip()}"
            )
            entries.append(entry)

    if not entries:
        await interaction.response.send_message("📭 Không tìm thấy kỹ năng bị động nào phù hợp.", ephemeral=True)
        return

    # Phân trang nếu quá 2000 ký tự
    chunks = []
    current = ""
    for entry in entries:
        if len(current) + len(entry) > 1900:
            chunks.append(current)
            current = entry
        else:
            current += entry
    if current:
        chunks.append(current)

    for i, chunk in enumerate(chunks):
        header = f"📘 **Kỹ năng bị động đã học của {p['name']}** (trang {i+1}/{len(chunks)}):"
        if i == 0:
            await interaction.response.send_message(f"{header}\n{chunk}", ephemeral=True)
        else:
            await interaction.followup.send(f"{header}\n{chunk}", ephemeral=True)


class UpgradeSkillView(discord.ui.View):
    def __init__(self, skill_id, uid):
        super().__init__(timeout=60)
        self.skill_id = skill_id
        self.uid = uid

    @discord.ui.button(label="⬆️ Nâng cấp", style=discord.ButtonStyle.green, custom_id="upgrade_button")
    async def upgrade_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        p = players.get(self.uid)
        skill = passive_skills.get(self.skill_id)
        if not p or not skill:
            await interaction.response.send_message("❌ Có lỗi xảy ra.", ephemeral=True)
            return

        level = p.get("passive_skills", {}).get(self.skill_id, 0)
        max_level = skill["max_level"]
        if level >= max_level:
            await interaction.response.send_message(f"🔺 {skill['name']} đã đạt cấp tối đa.", ephemeral=True)
            return

        next_level = level + 1
        player_class = p.get("class")
        correct_class = (player_class == skill["class"])

        using_gem = next_level > 10
        if using_gem:
            base_cost = (next_level - 10)
            
            # Cấp 21 trở đi: gem tốn gấp đôi
            multiplier = 2 if not correct_class else 1
            if next_level >= 21:
                multiplier *= 2

            gem_cost = base_cost * multiplier

            if p.get("gem", 0) < gem_cost:
                await interaction.response.send_message(f"💎 Không đủ gem (cần {gem_cost} gem).", ephemeral=True)
                return
            p["gem"] -= gem_cost
        else:
            base_cost = 1000 * next_level
            gold_cost = base_cost * (2 if not correct_class else 1)
            if p.get("gold", 0) < gold_cost:
                await interaction.response.send_message(f"💰 Không đủ vàng (cần {gold_cost} vàng).", ephemeral=True)
                return
            p["gold"] -= gold_cost

        # Tiến hành nâng cấp
        p.setdefault("passive_skills", {})[self.skill_id] = next_level
        save_players()

        # Tính hiệu ứng nâng cấp
        effects = skill.get("effects_per_level", {})
        effect_msg = ", ".join(
            f"{EFFECT_LABELS_VI.get(k, k)}: +{round(calculate_scaled_effect(v, next_level), 2)}"
            for k, v in effects.items()
        )

        await interaction.response.edit_message(
            content=(
                f"✅ Đã nâng cấp kỹ năng **{skill['name']}** lên cấp {next_level} "
                f"(tốn {'💎 ' + str(gem_cost) + ' gem' if using_gem else '💰 ' + str(gold_cost) + ' vàng'}).\n"
                f"📖 {skill['desc']}\n"
                f"🧪 Hiệu ứng hiện tại: {effect_msg}"
            ),
            view=UpgradeSkillView(self.skill_id, self.uid)
        )


@tree.command(name="learnpassive", description="Học hoặc nâng cấp kỹ năng bị động")
@app_commands.describe(skill_id="ID kỹ năng bị động (xem /passives để xem danh sách)")
async def learnpassive(interaction: discord.Interaction, skill_id: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    # Giới hạn số lượng kỹ năng bị động đã học
    if skill_id not in p.get("passive_skills", {}) and len(p.get("passive_skills", {})) >= 20:
        await interaction.response.send_message("⚠️ Bạn đã học tối đa 20 kỹ năng bị động. Hãy nâng cấp kỹ năng đã có hoặc xoá bớt.", ephemeral=True)
        return

    skill = passive_skills.get(skill_id)
    if not skill:
        await interaction.response.send_message("❌ Không tìm thấy kỹ năng bị động này.", ephemeral=True)
        return

    level = p.get("passive_skills", {}).get(skill_id, 0)
    effects = skill.get("effects_per_level", {})
    effect_msg = ""
    for k, v in effects.items():
        label = EFFECT_LABELS_VI.get(k, k.upper())
        value = calculate_scaled_effect(v, level)


        if "percent" in k or "bonus" in k or k == "effect_res":
            effect_msg += f"• {label}: +{round(value, 2)}%\n"
        elif k == "crit_dmg":
            effect_msg += f"• {label}: x{round(value, 2)}\n"
        else:
            effect_msg += f"• {label}: +{int(value)}\n"

    if not effect_msg:
        effect_msg = "Chưa có hiệu ứng nào."

    msg = (
        f"📘 Kỹ năng **{skill['name']}** - cấp {level}/{skill['max_level']}\n"
        f"📖 {skill['desc']}\n"
        f"🧪 Hiệu ứng hiện tại: {effect_msg if effect_msg else 'Chưa có'}"
    )

    view = UpgradeSkillView(skill_id, uid)
    await interaction.response.send_message(msg, view=view, ephemeral=True)

@tree.command(name="market_sell", description="Đăng bán một vật phẩm từ túi đồ (i) hoặc đồng hành (c).")
@app_commands.describe(source="i = inventory | c = companion", index="Vị trí trong kho hoặc danh sách", price="Giá bán (ngọc)")
async def market_sell(interaction: discord.Interaction, source: str, index: int, price: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    if price <= 0:
        await interaction.response.send_message("❗ Giá bán phải lớn hơn 0.", ephemeral=True)
        return

    p = players[uid]
    source = source.lower()
    item = None

    if source == "i":
        inventory = p.get("inventory", [])
        if not (0 <= index < len(inventory)):
            await interaction.response.send_message("❗ Vị trí vật phẩm trong túi không hợp lệ.", ephemeral=True)
            return
        item = inventory[index]
        if item.get("type") != "equip" or not item.get("unlocked", False):
            await interaction.response.send_message("❗ Vật phẩm này không thể giao dịch (đã khóa hoặc không phải trang bị).", ephemeral=True)
            return
        del inventory[index]

    elif source == "c":
        companions = p.get("companions", [])
        if not (0 <= index < len(companions)):
            await interaction.response.send_message("❗ Vị trí đồng hành không hợp lệ.", ephemeral=True)
            return
        item = companions[index]
        item["type"] = "companion"
        del companions[index]

    else:
        await interaction.response.send_message("❗ Loại nguồn không hợp lệ. Dùng `i` cho inventory hoặc `c` cho companion.", ephemeral=True)
        return
    import uuid

    # ...

    # Thêm vào chợ
    market = load_market()
    listing_id = str(uuid.uuid4())[:8]  # ID ngắn 8 ký tự
    market.append({
        "id": listing_id,
        "seller_id": uid,
        "item": item,
        "price": price,
        "type": item.get("type", "unknown")
    })
    save_market(market)
    save_players()

    item_name = item.get("item_id", item.get("name", "Vật phẩm"))
    await interaction.response.send_message(
        f"📦 Đã đăng bán `{item_name}` với giá 💎{price} ngọc. ID hàng: `{listing_id}`", ephemeral=True
    )

class MarketView(discord.ui.View):
    def __init__(self, interaction, filtered, companion_catalog, per_page=10):
        super().__init__(timeout=60)
        self.interaction = interaction
        self.filtered = filtered
        self.catalog = companion_catalog
        self.per_page = per_page
        self.page = 0
        self.total_pages = (len(filtered) - 1) // per_page + 1

        self.update_buttons()

    def update_buttons(self):
        self.clear_items()

        if self.page > 0:
            self.add_item(self.PreviousButton())
        if self.page < self.total_pages - 1:
            self.add_item(self.NextButton())

    def generate_embed(self):
        embed = discord.Embed(title=f"🛒 Chợ Giao Dịch (Trang {self.page+1}/{self.total_pages})", color=0xFFD700)
        start = self.page * self.per_page
        end = start + self.per_page

        for i, entry in enumerate(self.filtered[start:end], start=start):
            item = entry["item"]
            seller = entry["seller_id"]
            price = entry["price"]
            item_id = item.get("item_id") or item.get("id")

            item_type = item.get("type")
            if item_type == "equip":
                item_name = EQUIPMENT_LIBRARY.get(item_id, {}).get("name", item_id)
                rarity = item.get("rarity", "unknown").capitalize()
                bonus_str = ""
                if item.get("identify_count", 0):
                    bonus = item.get("bonus", {})
                    bonus_parts = [f"{k.upper()}: +{v}" for k, v in bonus.items() if v != 0]
                    bonus_str = "\n🔧 " + ", ".join(bonus_parts) if bonus_parts else ""
                embed.add_field(
                    name=f"{i+1}. {item_name} (Trang bị - {rarity}) (ID: `{entry.get('id', '???')}`)",
                    value=f"👤 Người bán: <@{seller}> — 💎 {price} ngọc{bonus_str}",
                    inline=False
                )
            elif item_type == "companion":
                item_data = next((c for c in self.catalog if c["id"] == item_id), None)
                item_name = item_data["name"] if item_data else item_id
                rarity = item.get("rarity", "unknown")
                level = item.get("level", 1)
                talent = item.get("talent", "?")
                embed.add_field(
                    name=f"{i+1}. {item_name} (Đồng hành - {RARITY_COLORS.get(rarity, 'common')}) (Lv.{level}) (ID: `{entry.get('id', '???')}`)",
                    value=f"👤 Người bán: <@{seller}> — 💎 {price} ngọc\n📊 Cấp: {level} | 🎖️ Talent: {talent}",
                    inline=False
                )
            else:
                item_name = item.get("name", item_id or "Không tên")
                embed.add_field(
                    name=f"{i+1}. {item_name} (ID: `{entry.get('id', '???')}`)",
                    value=f"👤 Người bán: <@{seller}> — 💎 {price} ngọc",
                    inline=False
                )
        return embed

    class PreviousButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="◀️ Trước", style=discord.ButtonStyle.primary)

        async def callback(self, interaction: discord.Interaction):
            view: MarketView = self.view
            view.page -= 1
            view.update_buttons()
            await interaction.response.edit_message(embed=view.generate_embed(), view=view)

    class NextButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="▶️ Tiếp", style=discord.ButtonStyle.primary)

        async def callback(self, interaction: discord.Interaction):
            view: MarketView = self.view
            view.page += 1
            view.update_buttons()
            await interaction.response.edit_message(embed=view.generate_embed(), view=view)

@tree.command(name="market_browse", description="Xem các vật phẩm hoặc đồng hành đang được bán.")
@app_commands.describe(
    slot="Lọc theo loại trang bị (vũ khí, giáp, mũ...)",
    name="Tìm theo tên vật phẩm hoặc đồng hành"
)
async def market_browse(interaction: discord.Interaction, slot: str = None, name: str = None):
    market = load_market()
    with open("companions.json", "r", encoding="utf-8") as f:
        companion_catalog = json.load(f)
    filtered = []

    name = name.lower() if name else None

    for entry in market:
        item = entry["item"]
        item_id = item.get("item_id")
        item_name = item.get("name", item_id or "Không tên")
        info = EQUIPMENT_LIBRARY.get(item_id, {}) if item.get("type") == "equip" else {}

        if slot and item.get("type") == "equip" and info.get("slot") != slot:
            continue
        if name and name not in item_name.lower():
            continue
        filtered.append(entry)

    if not filtered:
        await interaction.response.send_message("❌ Không có vật phẩm phù hợp đang được bán.", ephemeral=True)
        return

    view = MarketView(interaction, filtered, companion_catalog)
    await interaction.response.send_message(embed=view.generate_embed(), view=view, ephemeral=True)

@tree.command(name="market_buy", description="Mua một món đồ từ chợ.")
@app_commands.describe(item_id="ID của món hàng muốn mua")
async def market_buy(interaction: discord.Interaction, item_id: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    market = load_market()
    entry = next((e for e in market if e["id"] == item_id), None)
    if not entry:
        await interaction.response.send_message("❗ Không tìm thấy món hàng với ID đó.", ephemeral=True)
        return

    price = entry["price"]
    item = entry["item"]
    seller_id = entry["seller_id"]

    buyer = players[uid]
    if buyer.get("gem", 0) < price:
        await interaction.response.send_message("💎 Bạn không đủ ngọc.", ephemeral=True)
        return

    # Trừ vàng người mua
    buyer["gem"] -= price

    # Thêm vật phẩm tùy theo loại
    item_type = item.get("type")
    if item_type == "equip":
        buyer.setdefault("inventory", []).append(item)
        msg = f"🛒 Bạn đã mua trang bị `{item.get('item_id', 'Không rõ')}` với giá 💎 {price} ngọc."
    elif item_type == "companion":
        buyer.setdefault("companions", []).append(item)
        msg = f"🛒 Bạn đã mua đồng hành `{item.get('name', 'Không tên')}` với giá 💎 {price} ngọc."
    else:
        await interaction.response.send_message("❗ Loại vật phẩm không được hỗ trợ.", ephemeral=True)
        return

    # Trả vàng cho người bán nếu tồn tại
    if seller_id in players:
        players[seller_id]["gem"] += price


    # Xoá khỏi chợ
    market.remove(entry)
    save_market(market)
    save_players()

    await interaction.response.send_message(msg, ephemeral=True)

@tree.command(name="market_mine", description="Xem các món hàng bạn đã đăng bán.")
async def market_mine(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    market = load_market()
    my_items = [e for e in market if e["seller_id"] == uid]

    if not my_items:
        await interaction.response.send_message("📭 Bạn chưa đăng bán món nào.", ephemeral=True)
        return

    embed = discord.Embed(title="📦 Hàng bạn đã đăng bán", color=0x00BFFF)
    for e in my_items:
        item = e["item"]
        name = item.get("name", item.get("item_id", "Không tên"))
        item_type = item.get("type")
        id_text = f"ID: `{e['id']}`"
        if item_type == "equip":
            rarity = item.get("rarity", "unknown").capitalize()
            embed.add_field(
                name=f"{name} (Trang bị - {rarity})",
                value=f"{id_text} — 💎 {e['price']} ngọc",
                inline=False
            )
        elif item_type == "companion":
            rarity = item.get("rarity", "unknown").capitalize()
            embed.add_field(
                name=f"{name} (Đồng hành - {rarity})",
                value=f"{id_text} — 💎 {e['price']} ngọc",
                inline=False
            )
        else:
            embed.add_field(
                name=f"{name} (Khác)",
                value=f"{id_text} — 💰 {e['price']} vàng",
                inline=False
            )

    await interaction.response.send_message(embed=embed, ephemeral=True)


@tree.command(name="market_remove", description="Gỡ một món hàng bạn đã đăng bán khỏi chợ.")
@app_commands.describe(item_id="ID của món hàng muốn gỡ")
async def market_remove(interaction: discord.Interaction, item_id: str):
    uid = str(interaction.user.id)
    market = load_market()
    entry = next((e for e in market if e["id"] == item_id and e["seller_id"] == uid), None)

    if not entry:
        await interaction.response.send_message("❌ Không tìm thấy món hàng với ID đó, hoặc bạn không phải người bán.", ephemeral=True)
        return

    item = entry["item"]
    item_type = item.get("type")

    # Trả lại hàng
    player = players.get(uid)
    if item_type == "equip":
        player.setdefault("inventory", []).append(item)
    elif item_type == "companion":
        player.setdefault("companions", []).append(item)
    else:
        await interaction.response.send_message("❗ Loại vật phẩm không được hỗ trợ.", ephemeral=True)
        return

    # Gỡ khỏi market
    market.remove(entry)
    save_market(market)
    save_players()

    await interaction.response.send_message("✅ Đã gỡ món hàng khỏi chợ và trả lại cho bạn.", ephemeral=True)


@tree.command(name="summon", description="Triệu hồi 1 companion ngẫu nhiên nếu bạn có vật phẩm triệu hồi.")
async def summon_companion(interaction: discord.Interaction):
    user_id = str(interaction.user.id)

    # Load lại dữ liệu người chơi
    load_players()
    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    player = players[user_id]

    # ❌ Kiểm tra số lượng đồng hành tối đa
    companions = player.get("companions", [])
    if len(companions) >= 24:
        await interaction.response.send_message("📦 Bạn đã có tối đa 24 đồng hành. Hãy giải phóng bớt để triệu hồi thêm!", ephemeral=True)
        return

    # ✅ Tìm vật phẩm triệu hồi
    summon_item = None
    for item in player.get("inventory", []):
        if item.get("type") == "summon" and item.get("amount", 0) > 0:
            summon_item = item
            break

    if not summon_item:
        await interaction.response.send_message("⚠️ Bạn không có vật phẩm nào để triệu hồi!", ephemeral=True)
        return

    # Trừ 1 vật phẩm
    summon_item["amount"] -= 1
    if summon_item["amount"] <= 0:
        player["inventory"].remove(summon_item)

    # Tạo companion mới
    new_companion = generate_random_companion(player)
    auto_release = player.get("auto_release_rarities", [])

    if new_companion["rarity"] in auto_release:
        # ✅ Tự động giải phóng và nhận mảnh
        rarity = new_companion["rarity"]
        shard_amount = {
            "common": 1,
            "uncommon": 5,
            "rare": 64,
            "epic": 405,
            "legendary": 1458
        }.get(rarity, 1)

        # Thêm vào inventory
        inventory = player.setdefault("inventory", [])
        shard = next((i for i in inventory if i.get("item_id") == "companion_memoryshard"), None)
        if shard:
            shard["amount"] += shard_amount
        else:
            inventory.append({
                "item_id": "companion_memoryshard",
                "name": "Mảnh Ký Ức Đồng Hành",
                "type": "material",
                "amount": shard_amount
            })

        save_players()

        await interaction.response.send_message(
            f"💫 Bạn đã triệu hồi đồng hành **{new_companion['name']}** ({rarity.capitalize()}), "
            f"nhưng nó đã được tự động giải phóng.\n"
            f"📦 Nhận được **{shard_amount}x Mảnh Ký Ức Đồng Hành**.",
            ephemeral=True
        )
        return
    else:
        player.setdefault("companions", []).append(new_companion)

    # Lưu lại dữ liệu
    save_players()

    # Gửi kết quả
    await interaction.response.send_message(
        f"✨ Bạn đã triệu hồi đồng hành **{new_companion['name']}** "
        f"({CLASS_LABELS.get(new_companion['class'], new_companion['class'].title())} - {RARITY_COLORS.get(new_companion['rarity'], new_companion['rarity'].capitalize())})!\n"
        f"🎖️ Thiên phú: {new_companion['talent']}\n"
        f"📊 Chỉ số: 💪 Sức mạnh: {new_companion['str']}, 🎯 Nhanh nhẹn: {new_companion['dex']}, "
        f"🧠 Trí lực: {new_companion['int']}, 🛡️ Thể lực: {new_companion['vit']}, 🧘 Cảm nhận: {new_companion['sen']}"
    )

@tree.command(name="companions", description="Xem danh sách đồng hành bạn đang sở hữu.")
async def show_companions(interaction: discord.Interaction):
    user_id = str(interaction.user.id)

    # Load dữ liệu
    load_players()
    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    player = players[user_id]
    companions = player.get("companions", [])

    if not companions:
        await interaction.response.send_message("😕 Bạn chưa có đồng hành nào.", ephemeral=True)
        return

    # Tạo Embed
    embed = discord.Embed(
        title=f"🐾 Danh sách đồng hành của {player['name']}",
        color=discord.Color.purple()
    )

    for i, comp in enumerate(companions, start=1):
        embed.add_field(
            name=f"{i}. {comp['name']} ({comp['rarity'].capitalize()} - {comp['class'].title()})",
            value=(
                f"🎖️ Talent: **{comp['talent']}** | Cấp: **{comp['level']}**\n"
                f"📊 STR: `{comp['str']}` | DEX: `{comp['dex']}` | INT: `{comp['int']}` | VIT: `{comp['vit']} | SEN: `{comp['sen']}`"
            ),
            inline=False
        )
    class AutoReleaseDropdown(discord.ui.Select):
        def __init__(self, selected):
            options = [
                discord.SelectOption(label=rar.capitalize(), value=rar, default=rar in selected)
                for rar in ["common", "uncommon", "rare", "epic", "legendary"]
            ]
            super().__init__(
                placeholder="🌀 Chọn phẩm chất sẽ tự động giải phóng khi triệu hồi...",
                options=options,
                min_values=0,
                max_values=len(options)
            )

        async def callback(self, interaction: discord.Interaction):
            player["auto_release_rarities"] = self.values
            save_players()
            await interaction.response.send_message(
                f"✅ Đã cập nhật phẩm chất tự giải phóng: {', '.join(r.capitalize() for r in self.values)}",
                ephemeral=True
            )

    class AutoReleaseView(discord.ui.View):
        def __init__(self, selected):
            super().__init__()
            self.add_item(AutoReleaseDropdown(selected))

    await interaction.response.send_message(embed=embed, view=AutoReleaseView(player.get("auto_release_rarities", [])), ephemeral=True)

class ConfirmReleaseView(discord.ui.View):
    def __init__(self, player_id, companion, comp_name, timeout=20):
        super().__init__(timeout=timeout)
        self.player_id = player_id
        self.target_companion = companion
        self.comp_name = comp_name

    @discord.ui.button(label="✅ Xác nhận giải phóng", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = str(interaction.user.id)
        if user_id != self.player_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        player = players.get(user_id)
        if not player:
            await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
            return

        companion_list = player.get("companions", [])
        for i, comp in enumerate(companion_list):
            if comp == self.target_companion:
                del companion_list[i]
                break
        else:
            await interaction.response.send_message("❌ Không tìm thấy đồng hành để giải phóng.", ephemeral=True)
            return

        # Tính số mảnh ký ức dựa trên phẩm chất
        rarity = self.target_companion.get("rarity", "common")
        shard_amounts = {
            "common": 1,
            "uncommon": 5,
            "rare": 64,
            "epic": 81 * 5,
            "legendary": 81 * 18
        }
        amount = shard_amounts.get(rarity, 1)

        # Thêm vào inventory
        inventory = player.setdefault("inventory", [])
        for item in inventory:
            if item.get("item_id") == "companion_memoryshard":
                item["amount"] += amount
                break
        else:
            # Nếu chưa có thì thêm mới
            inventory.append({
                "item_id": "companion_memoryshard",
                "name": "Mảnh Ký Ức Đồng Hành",
                "type": "material",
                "amount": amount
            })

        save_players()
        await interaction.response.edit_message(
            content=f"🦋 Bạn đã giải phóng đồng hành **{self.target_companion['name']}** thành công và nhận được **{amount}x Mảnh Ký Ức Đồng Hành**.",
            view=None
        )

    @discord.ui.button(label="❌ Hủy", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if str(interaction.user.id) != self.player_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        await interaction.response.edit_message(
            content=f"❎ Đã hủy giải phóng đồng hành **{self.comp_name}**.",
            embed=None,
            view=None
        )

class CombinedCompanionView(discord.ui.View):
    def __init__(self, player_id, index, comp_name, companion, timeout=60):
        super().__init__(timeout=timeout)
        self.player_id = player_id
        self.index = index
        self.comp_name = comp_name
        self.companion = companion

        self.add_item(self.ReleaseButton())
        self.add_item(self.PassiveSkillButton())
        self.add_item(self.BattleButton())

        # ➕ Xem kỹ năng chủ động nếu có
        if companion.get("offensives"):
            self.add_item(self.ActiveSkillButton())
        # ➕ Gỡ kỹ năng chủ động nếu có skill khác với unique
        if any(skill_id != companion.get("unique_skill_id") for skill_id in companion.get("offensives", [])):
            try:
                self.add_item(RemoveOneActiveSkillSelect(player_id, companion))
            except ValueError:
                pass  # Không có skill nào để gỡ


    class ReleaseButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🔥 Giải phóng đồng hành", style=discord.ButtonStyle.danger)

        async def callback(self, interaction: discord.Interaction):
            view: CombinedCompanionView = self.view
            user_id = str(interaction.user.id)
            if user_id != view.player_id:
                await interaction.response.send_message("⛔ Bạn không có quyền này.", ephemeral=True)
                return

            confirm_view = ConfirmReleaseView(view.player_id, view.companion, view.comp_name)
            await interaction.response.edit_message(
                content=f"⚠️ Bạn có chắc muốn giải phóng đồng hành **{view.comp_name}** không?",
                embed=None,
                view=confirm_view,
            )

    class PassiveSkillButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="📘 Xem kỹ năng bị động", style=discord.ButtonStyle.blurple)

        async def callback(self, interaction: discord.Interaction):
            view: CombinedCompanionView = self.view
            embed = create_passive_skill_embed(view.companion)
            await interaction.response.send_message(embed=embed, ephemeral=True)

    class ActiveSkillButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🗡️ Xem kỹ năng chủ động", style=discord.ButtonStyle.success)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            embed = create_offensive_skill_embed(view.companion)
            await interaction.response.send_message(embed=embed, ephemeral=True)


    class BattleButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="⚔️ Chọn ra trận", style=discord.ButtonStyle.primary)

        async def callback(self, interaction: discord.Interaction):
            view: CombinedCompanionView = self.view
            user_id = str(interaction.user.id)
            if user_id != view.player_id:
                await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
                return

            player = players.get(user_id)
            if not player:
                await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
                return

            companions = player.get("companions", [])
            if view.index >= len(companions):
                await interaction.response.send_message("❌ Đồng hành không tồn tại.", ephemeral=True)
                return

            # Trả lại đồng hành cũ (nếu có)
            old_battle = player.get("battle_companion", {}).get("data") if isinstance(player.get("battle_companion"), dict) else None
            if old_battle:
                player["companions"].append(old_battle)


            # Cập nhật đồng hành ra trận mới
            companion = companions.pop(view.index)
            player["battle_companion"] = {"data": companion}
            save_players()


            await interaction.response.send_message(
                f"⚔️ **{companion['name']}** đã được chọn làm đồng hành ra trận!",
                ephemeral=True
            )

@tree.command(name="companion_info", description="Xem thông tin chi tiết của một đồng hành theo thứ tự.")
@app_commands.describe(index="Số thứ tự của đồng hành trong danh sách")
async def companion_info(interaction: discord.Interaction, index: int):
    user_id = str(interaction.user.id)

    load_players()
    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    player = players[user_id]
    companion = get_companion_by_index(player, index-1)

    if not companion:
        await interaction.response.send_message(f"❌ Không tìm thấy đồng hành số **{index}**.", ephemeral=True)
        return

    embed = create_companion_embed(companion)
    view = CombinedCompanionView(user_id, index-1, companion["name"], companion)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class BattleCompanionView(discord.ui.View):
    def __init__(self, player_id, companion, timeout=60):
        super().__init__(timeout=timeout)
        self.player_id = player_id
        self.companion = companion

        self.add_item(self.RetrieveButton())
        self.add_item(self.PassiveSkillButton())
        self.add_item(self.TrainButton())
        self.add_item(self.ResetTalentButton())
        self.add_item(self.RenameCompanionButton())
        self.add_item(self.PublicShareButton())
        self.add_item(self.UpgradeRarityButton())
        

        if companion.get("passives"):
            self.add_item(RemoveOnePassiveSkillSelect(player_id, companion))
        
        # ➕ Nếu có kỹ năng chủ động thì thêm nút
        if companion.get("offensives"):
            self.add_item(self.ActiveSkillButton())
        try:
            removable_view = RemoveOneActiveSkillSelect(player_id, companion)
            self.add_item(removable_view)
        except ValueError:
            pass  # Không có kỹ năng có thể gỡ, bỏ qua

    class TrainButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🧪 Huấn luyện", style=discord.ButtonStyle.primary)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            user_id = str(interaction.user.id)
            if user_id != view.player_id:
                await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
                return

            player = players.get(user_id)
            if not player:
                await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
                return

            inventory = player.get("inventory", [])
            found_item = None
            item_info = None

            for item in inventory:
                item_id = item.get("item_id")
                if not item_id:
                    continue  # Bỏ qua vật phẩm không có item_id (có thể là vàng, gem, hoặc lỗi)
                
                item_info = load_fame_shop().get(item_id, {})
                if item_info.get("effect") == "training_companion":
                    found_item = item
                    break


            if not found_item:
                await interaction.response.send_message("⚠️ Bạn không có vật phẩm huấn luyện đồng hành!", ephemeral=True)
                return

            # ✅ Tăng EXP bằng hàm chuẩn
            companion = view.companion
            exp_msg = give_companion_exp(companion, 200_000)

            # ✅ Trừ vật phẩm
            found_item["amount"] -= 1
            if found_item["amount"] <= 0:
                inventory.remove(found_item)

            save_players()
            await interaction.response.send_message(
                f"🧪 Đồng hành đã được huấn luyện!\n📦 Đã sử dụng vật phẩm **{item_info.get('name', 'Không rõ')}**.{exp_msg}",
                ephemeral=True
            )

    class RenameCompanionButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="📝 Đổi tên", style=discord.ButtonStyle.secondary)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            user_id = str(interaction.user.id)
            if user_id != view.player_id:
                await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
                return

            player = players.get(user_id)
            if not player:
                await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
                return

            companion = view.companion
            inventory = player.get("inventory", [])

            # ⚠️ Kiểm tra xem đã từng đổi tên chưa
            is_first_time = not companion.get("has_renamed", False)
            rename_item = None

            if not is_first_time:
                rename_item = next((item for item in inventory if item.get("item_id") == "rename_stone"), None)
                if not rename_item or rename_item.get("amount", 0) < 1:
                    await interaction.response.send_message("⚠️ Bạn không có **Đá Khắc Tên** để đổi tên đồng hành.", ephemeral=True)
                    return

            await interaction.response.send_message("✏️ Nhập tên mới cho đồng hành của bạn (tối đa 50 ký tự):", ephemeral=True)

            def check(m):
                return m.author.id == interaction.user.id and m.channel == interaction.channel

            try:
                msg = await interaction.client.wait_for("message", check=check, timeout=30.0)
            except asyncio.TimeoutError:
                await interaction.followup.send("⌛ Đã hết thời gian chờ nhập tên mới.", ephemeral=True)
                return

            new_name = msg.content.strip()
            if len(new_name) == 0 or len(new_name) > 50:
                await interaction.followup.send("❗ Tên không hợp lệ. Vui lòng đặt tên từ 1 đến 50 ký tự.", ephemeral=True)
                return

            old_name = companion.get("name")
            companion["name"] = new_name
            companion["has_renamed"] = True  # ✅ Đánh dấu đã đổi tên

            if not is_first_time:
                rename_item["amount"] -= 1
                if rename_item["amount"] <= 0:
                    inventory.remove(rename_item)

            save_players()

            await interaction.followup.send(
                f"✅ Tên đồng hành đã được đổi từ **{old_name}** sang **{new_name}**."
                + ("" if is_first_time else "\n📦 Đã tiêu hao 1 **Đá Khắc Tên**."),
                ephemeral=True
            )

    class ActiveSkillButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🗡️ Xem kỹ năng chủ động", style=discord.ButtonStyle.success)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            embed = create_offensive_skill_embed(view.companion)
            await interaction.response.send_message(embed=embed, ephemeral=True)

    class ResetTalentButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🧬 Tẩy Tủy", style=discord.ButtonStyle.danger)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            user_id = str(interaction.user.id)
            if user_id != view.player_id:
                await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
                return

            player = players.get(user_id)
            if not player:
                await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
                return

            inventory = player.get("inventory", [])
            reset_stone = next((item for item in inventory if item.get("item_id") == "talent_reset_stone"), None)
            if not reset_stone or reset_stone.get("amount", 0) < 1:
                await interaction.response.send_message("⚠️ Bạn không có **Đá Tẩy Tủy** để sử dụng!", ephemeral=True)
                return

            companion = view.companion
            # Lưu lại id, rarity và name (nếu có)
            new_struct = {
                "id": companion["id"],
                "rarity": companion["rarity"],
                "name": companion.get("name")  # Giữ lại tên nếu người chơi đã đổi
            }

            # Tạo lại đồng hành
            new_companion = receive_companion(user_id, new_struct)
            if not new_companion:
                await interaction.response.send_message("❗ Không thể tạo lại đồng hành.", ephemeral=True)
                return

            # Gán lại vào battle_companion
            player["battle_companion"] = {"data": new_companion}

            # Trừ đá tẩy tủy
            reset_stone["amount"] -= 1
            if reset_stone["amount"] <= 0:
                inventory.remove(reset_stone)

            save_players()

            await interaction.response.send_message(
                f"🧬 Đồng hành đã được **Tẩy Tủy** thành công!\n🎲 Thiên Phú mới: **{new_companion['talent']}**",
                ephemeral=True
            )

    class RetrieveButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🔁 Thu hồi đồng hành", style=discord.ButtonStyle.secondary)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            user_id = str(interaction.user.id)
            if user_id != view.player_id:
                await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
                return

            player = players.get(user_id)
            if not player:
                await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
                return

            # Đưa đồng hành trở lại danh sách
            player.setdefault("companions", []).append(view.companion)
            player["battle_companion"] = None
            save_players()

            await interaction.response.send_message("✅ Đồng hành đã được thu hồi vào danh sách!", ephemeral=True)

    class PassiveSkillButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="📘 Xem kỹ năng bị động", style=discord.ButtonStyle.blurple)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            embed = create_passive_skill_embed(view.companion)
            await interaction.response.send_message(embed=embed, ephemeral=True)

    class PublicShareButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="👁️ Công khai đồng hành", style=discord.ButtonStyle.secondary)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            embed = create_companion_embed(view.companion)
            embed.title += " 🛡️ (Công khai)"

            await interaction.response.send_message(
                f"👁️ **{interaction.user.display_name}** chia sẻ đồng hành của mình:",
                embed=embed,
                ephemeral=False
            )

    class UpgradeRarityButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🌟 Tăng Bậc", style=discord.ButtonStyle.success)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            user_id = str(interaction.user.id)
            if user_id != view.player_id:
                await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
                return

            player = players.get(user_id)
            if not player:
                await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
                return

            companion = view.companion
            current_rarity = companion.get("rarity", "common")

            # Xác định rarity tiếp theo
            rarities = ["common", "uncommon", "rare", "epic", "legendary"]
            if current_rarity not in rarities:
                await interaction.response.send_message("❗ Phẩm chất không hợp lệ.", ephemeral=True)
                return

            current_index = rarities.index(current_rarity)
            if current_index >= len(rarities) - 1:
                await interaction.response.send_message("🔒 Đồng hành đã đạt phẩm chất cao nhất (**Legendary**).", ephemeral=True)
                return

            next_rarity = rarities[current_index + 1]

            # Tính số mảnh cần thiết
            cost_map = {
                "common": 9,
                "uncommon": 81,
                "rare": 81 * 9,
                "epic": 81 * 9 * 9
            }
            cost = cost_map.get(current_rarity, 0)

            inventory = player.setdefault("inventory", [])
            shard = next((i for i in inventory if i.get("item_id") == "companion_memoryshard"), None)
            shard_amount = shard["amount"] if shard else 0

            if shard_amount < cost:
                await interaction.response.send_message(
                    f"🔸 Bạn có **{shard_amount}** Mảnh Ký Ức.\n"
                    f"❗ Cần **{cost}** mảnh để tăng từ **{current_rarity.capitalize()}** ➜ **{next_rarity.capitalize()}**.",
                    ephemeral=True
                )
                return

            # Trừ mảnh
            shard["amount"] -= cost
            if shard["amount"] <= 0:
                inventory.remove(shard)

            # Tăng phẩm chất
            companion["rarity"] = next_rarity
            save_players()

            await interaction.response.send_message(
                f"🌟 Đồng hành đã tăng bậc từ **{current_rarity.capitalize()}** ➜ **{next_rarity.capitalize()}**!\n"
                f"📦 Đã tiêu hao **{cost}x Mảnh Ký Ức Đồng Hành**.",
                ephemeral=True
            )


class RemoveOneActiveSkillSelect(discord.ui.Select):
    def __init__(self, player_id, companion):
        self.player_id = player_id
        self.companion = companion

        all_skills = load_companion_skills()  # Trả về dict {id: {...}}
        with open("companionskills.json", "r", encoding="utf-8") as f:
            json_skills = json.load(f)
        all_skills.update(json_skills)

        with open("companions.json", "r", encoding="utf-8") as f:
            catalog = json.load(f)
        catalog_entry = next((c for c in catalog if c["id"] == companion.get("id")), None)
        unique_id = catalog_entry.get("unique_skill_id") if catalog_entry else None

        options = []

        for skill_obj in companion.get("offensives", []):
            skill_id = skill_obj.get("id")
            if not skill_id or skill_id == unique_id:
                continue  # Bỏ qua skill đặc trưng hoặc thiếu id

            skill_data = all_skills.get(skill_id, skill_obj)  # Ưu tiên lấy từ thư viện

            options.append(discord.SelectOption(
                label=skill_data.get("name", skill_id),
                value=skill_id,
                description=skill_data.get("desc", "")[:80]
            ))

        if not options:
            raise ValueError("No removable skills to display")

        super().__init__(
            placeholder="🗑️ Gỡ kỹ năng chủ động...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.player_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        selected_id = self.values[0]
        if selected_id == self.companion.get("unique_skill_id"):
            await interaction.response.send_message("❗ Không thể gỡ kỹ năng độc nhất.", ephemeral=True)
            return

        # Tìm và gỡ skill theo id
        original_count = len(self.companion.get("offensives", []))
        self.companion["offensives"] = [
            s for s in self.companion["offensives"] if s.get("id") != selected_id
        ]

        if len(self.companion["offensives"]) < original_count:
            save_players()
            await interaction.response.send_message(
                f"🗑️ Đã gỡ kỹ năng chủ động **{selected_id}** khỏi đồng hành.",
                ephemeral=True
            )
        else:
            await interaction.response.send_message("❗ Kỹ năng đã bị gỡ hoặc không tồn tại.", ephemeral=True)

class RemoveOnePassiveSkillSelect(discord.ui.Select):
    def __init__(self, player_id, companion):
        self.player_id = player_id
        self.companion = companion

        options = []
        companion_skills_data = load_comp_passive_skills()  # GỌI HÀM để lấy dict

        for p in companion.get("passives", []):
            skill_id = p["id"] if isinstance(p, dict) and "id" in p else p  # Lấy ID từ dict hoặc string
            pdata = companion_skills_data.get(skill_id)
            if pdata:
                options.append(discord.SelectOption(
                    label=pdata["name"],
                    value=skill_id,
                    description=pdata.get("desc", "")[:80]
                ))

        super().__init__(
            placeholder="🧹 Gỡ kỹ năng bị động...",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.player_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        selected_id = self.values[0]
        original_len = len(self.companion["passives"])
        self.companion["passives"] = [
            p for p in self.companion["passives"]
            if (p.get("id") if isinstance(p, dict) else p) != selected_id
        ]

        if len(self.companion["passives"]) < original_len:
            save_players()
            skill_name = load_comp_passive_skills()[selected_id]["name"]
            await interaction.response.send_message(
                f"🧹 Đã gỡ kỹ năng bị động **{skill_name}** khỏi đồng hành.", ephemeral=True
            )
        else:
            await interaction.response.send_message("❗ Kỹ năng đã bị gỡ hoặc không tồn tại.", ephemeral=True)

@tree.command(name="companion_battle_info", description="Xem thông tin của đồng hành đang ra trận.")
async def companion_battle_info(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    load_players()

    player = players.get(user_id)
    if not player:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    companion = player.get("battle_companion", {}).get("data")
    if not companion:
        await interaction.response.send_message("⚠️ Bạn chưa chọn đồng hành nào ra trận.", ephemeral=True)
        return

    embed = create_companion_embed(companion)
    embed.title += " 🛡️ (Đang ra trận)"
    view = BattleCompanionView(user_id, companion)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class LearnPassiveSkillView(discord.ui.View):
    def __init__(self, player_id, companion, skill_id):
        super().__init__(timeout=60)
        self.player_id = player_id
        self.companion = companion
        self.skill_id = skill_id

    @discord.ui.button(label="⬆️ Nâng cấp", style=discord.ButtonStyle.green)
    async def upgrade(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = str(interaction.user.id)
        if user_id != self.player_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        player = players.get(user_id)
        if not player:
            await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
            return

        skill_data = companion_passives.get(self.skill_id)
        if not skill_data:
            await interaction.response.send_message("❌ Kỹ năng không tồn tại.", ephemeral=True)
            return

        passives = self.companion.setdefault("passives", [])
        existing = next((s for s in passives if s["id"] == self.skill_id), None)
        current_level = existing["level"] if existing else 0
        next_level = current_level + 1
        max_level = skill_data.get("max_level", 1)

        if current_level >= max_level:
            await interaction.response.send_message("🔺 Kỹ năng đã đạt cấp tối đa.", ephemeral=True)
            return

        skill_class = skill_data.get("class")
        companion_class = self.companion.get("class")
        multiplier = 2 if skill_class and skill_class != companion_class else 1

        gold_cost = 0
        gem_cost = 0
        if next_level <= 10:
            gold_cost = next_level * 1000 * multiplier
        elif next_level <= 20:
            gem_cost = (next_level - 10) * multiplier
        else:
            gem_cost = (next_level - 10) * 2 * multiplier

        if player.get("gold", 0) < gold_cost:
            await interaction.response.send_message(f"💰 Không đủ vàng (cần {gold_cost}).", ephemeral=True)
            return
        if player.get("gem", 0) < gem_cost:
            await interaction.response.send_message(f"💎 Không đủ gem (cần {gem_cost}).", ephemeral=True)
            return

        player["gold"] -= gold_cost
        player["gem"] -= gem_cost

        if existing:
            existing["level"] = next_level
        else:
            passives.append({ "id": self.skill_id, "level": 1 })

        save_players()

        # Tính hiệu ứng hiện tại
        effects = skill_data.get("effects_per_level", {})
        effect_msg = ""
        for stat, val in effects.items():
            label = EFFECT_LABELS_VI.get(stat, stat.upper())
            value = calculate_scaled_effect(val, next_level)
            if "percent" in stat or stat in ["effect_res", "bonus"]:
                effect_msg += f"• {label}: +{round(value, 2)}%\n"
            elif stat == "crit_dmg":
                effect_msg += f"• {label}: x{round(value, 2)}\n"
            else:
                effect_msg += f"• {label}: +{int(value)}\n"

        cost_msg = f"{'💰 ' + str(gold_cost) if gold_cost else '💎 ' + str(gem_cost)}"

        await interaction.response.edit_message(
            content=(
                f"✅ Đã nâng cấp kỹ năng **{skill_data['name']}** lên cấp {next_level} "
                f"(tốn {cost_msg}).\n"
                f"📖 {skill_data['desc']}\n"
                f"🧪 Hiệu ứng hiện tại:\n{effect_msg or 'Không có'}"
                + (" ⚠️ (Hệ khác nên tốn gấp đôi)" if multiplier == 2 else "")
            ),
            view=LearnPassiveSkillView(self.player_id, self.companion, self.skill_id)
        )

class CompanionPassivePaginator(View):
    def __init__(self, interaction, companion, passives, class_name, skills):
        super().__init__(timeout=60)
        self.interaction = interaction
        self.companion = companion
        self.learned = passives
        self.class_name = class_name
        self.skills = skills

        self.page = 0
        self.per_page = 7
        self.max_page = (len(skills) - 1) // self.per_page

        self.prev_button.disabled = True
        if self.max_page == 0:
            self.next_button.disabled = True

    def get_embed(self):
        embed = discord.Embed(
            title=f"📚 Kỹ năng bị động có thể học ({self.class_name.title()})",
            description=f"🔸 Đồng hành: **{self.companion['name']}**\n🔸 Đã học: {len(self.learned)}/14\nTrang {self.page+1}/{self.max_page+1}",
            color=discord.Color.orange()
        )

        start = self.page * self.per_page
        end = start + self.per_page
        items = self.skills[start:end]

        for sid, skill in items:
            current_level = next((s["level"] for s in self.learned if s["id"] == sid), 0)
            max_level = skill.get("max_level", 1)
            effects = skill.get("effects_per_level", {})

            effect_lines = []
            for stat, val in effects.items():
                label = EFFECT_LABELS_VI.get(stat, stat.upper())
                value = calculate_scaled_effect(val, current_level)
                effect_lines.append(f"• {label}: +{value}")

            embed.add_field(
                name=f"📘 {skill['name']} (Lv {current_level}/{max_level})",
                value=(
                    f"{skill['desc']}\n"
                    + "\n".join(effect_lines)
                    + f"\n➡️ `/companion_learnable_passives id:{sid}` để xem chi tiết"
                ),
                inline=False
            )
        return embed

    @discord.ui.button(label="◀️", style=discord.ButtonStyle.gray)
    async def prev_button(self, interaction: discord.Interaction, button: Button):
        if self.page > 0:
            self.page -= 1
            self.next_button.disabled = False
            if self.page == 0:
                self.prev_button.disabled = True
            await interaction.response.edit_message(embed=self.get_embed(), view=self)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.gray)
    async def next_button(self, interaction: discord.Interaction, button: Button):
        if self.page < self.max_page:
            self.page += 1
            self.prev_button.disabled = False
            if self.page == self.max_page:
                self.next_button.disabled = True
            await interaction.response.edit_message(embed=self.get_embed(), view=self)


@tree.command(name="companion_learnable_passives", description="Xem kỹ năng bị động mà đồng hành ra trận có thể học.")
@app_commands.describe(
    class_name="(Tuỳ chọn) Xem kỹ năng bị động của class khác",
    id="(Tuỳ chọn) Xem chi tiết kỹ năng cụ thể"
)
async def companion_learnable_passives(interaction: discord.Interaction, class_name: str = None, id: str = None):
    user_id = str(interaction.user.id)
    load_players()

    player = players.get(user_id)
    if not player:
        await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
        return

    battle = player.get("battle_companion")
    if not battle:
        await interaction.response.send_message("⚠️ Bạn chưa chọn đồng hành ra trận.", ephemeral=True)
        return

    companion = battle["data"]
    if not companion:
        await interaction.response.send_message("❌ Không tìm thấy đồng hành ra trận.", ephemeral=True)
        return

    current_class = class_name if class_name else companion["class"]
    passives = companion.get("passives", [])

    # 🟦 Nếu truyền ID → Hiện chi tiết
    if id:
        skill = companion_passives.get(id)
        if not skill:
            await interaction.response.send_message(f"❌ Không tìm thấy kỹ năng `{id}`.", ephemeral=True)
            return

        current_level = next((s["level"] for s in passives if s["id"] == id), 0)
        max_level = skill.get("max_level", 1)
        effects = skill.get("effects_per_level", {})

        effect_lines = []
        for stat, val in effects.items():
            label = EFFECT_LABELS_VI.get(stat, stat.upper())
            effect_lines.append(f"• {label}: +{val} mỗi cấp")


        embed = discord.Embed(
            title=f"📘 {skill['name']} (Lv {current_level}/{max_level})",
            description=skill["desc"],
            color=discord.Color.blue()
        )
        embed.add_field(name="Class", value=f"`{skill['class']}`", inline=True)
        embed.add_field(name="Chi phí nâng cấp", value=f"`{(current_level + 1) * 1000} vàng`", inline=True)
        if effect_lines:
            embed.add_field(name="✨ Hiệu ứng mỗi cấp", value="\n".join(effect_lines), inline=False)

        # Gửi cùng nút học nếu chưa max
        if current_level < max_level:
            view = LearnPassiveSkillView(user_id, companion, id)
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    # 🟦 Không có id → hiện danh sách theo trang
    skills = [
        (sid, s) for sid, s in companion_passives.items()
        if s.get("class") == current_class
    ]

    if not skills:
        await interaction.response.send_message(f"⚠️ Không có kỹ năng bị động nào cho class `{current_class}`.", ephemeral=True)
        return

    paginator = CompanionPassivePaginator(interaction, companion, passives, current_class, skills)
    embed = paginator.get_embed()
    await interaction.response.send_message(embed=embed, view=paginator, ephemeral=True)

class LearnOffensiveButton(discord.ui.View):
    def __init__(self, skill_id, skill_name):
        super().__init__(timeout=30)
        self.skill_id = skill_id
        self.skill_name = skill_name

    @discord.ui.button(label="🎓 Học kỹ năng", style=discord.ButtonStyle.success)
    async def learn_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = str(interaction.user.id)
        load_players()

        player = players.get(user_id)
        if not player:
            await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
            return

        companion = get_battle_companion(player)
        if not companion:
            await interaction.response.send_message("⚠️ Bạn chưa chọn đồng hành ra trận.", ephemeral=True)
            return

        if self.skill_id in companion.get("offensives", []):
            await interaction.response.send_message("✅ Đồng hành đã học kỹ năng này.", ephemeral=True)
            return

        if len(companion.get("offensives", [])) >= 3:
            await interaction.response.send_message("⚠️ Đồng hành đã học tối đa 3 kỹ năng chủ động.", ephemeral=True)
            return

        skills = load_companion_skills()
        skill_data = skills.get(self.skill_id)
        if not skill_data:
            await interaction.response.send_message("❌ Không tìm thấy kỹ năng.", ephemeral=True)
            return

        price = skill_data.get("price", 0)
        if player["gold"] < price:
            await interaction.response.send_message(f"💰 Bạn cần {price} vàng để học kỹ năng này.", ephemeral=True)
            return

        # Trừ vàng và thêm kỹ năng
        player["gold"] -= price
        # Thêm ID vào bản sao của skill trước khi thêm vào đồng hành
        skill_to_add = skill_data.copy()
        skill_to_add["id"] = self.skill_id
        companion.setdefault("offensives", []).append(skill_to_add)

        save_players()

        await interaction.response.edit_message(
            content=f"🎉 Đồng hành **{companion['name']}** đã học kỹ năng **{self.skill_name}**!",
            view=None
        )

class OffensiveSkillPaginator(discord.ui.View):
    def __init__(self, interaction, companion, player, skills, skill_type=None):
        super().__init__(timeout=60)
        self.interaction = interaction
        self.skills_data = skills
        self.skill_type = skill_type
        self.companion = companion
        self.player = player

        self.skills_list = [
            (sid, s) for sid, s in skills.items()
            if is_offensive_skill(s) and (skill_type is None or s["type"] == skill_type)
        ]
        self.page = 0
        self.per_page = 10
        self.max_page = (len(self.skills_list) - 1) // self.per_page

        # Disable prev/next nếu cần
        self.prev_button.disabled = True
        if self.max_page == 0:
            self.next_button.disabled = True

    def get_page_embed(self):
        start = self.page * self.per_page
        end = start + self.per_page
        items = self.skills_list[start:end]

        embed = discord.Embed(
            title=f"📘 Kỹ năng chủ động có thể học (Trang {self.page + 1}/{self.max_page + 1})",
            color=discord.Color.blue()
        )

        if not items:
            embed.description = "Không có kỹ năng nào phù hợp."
            return embed

        for sid, skill in items:
            name = skill['name']
            desc = skill.get("desc", "")
            price = skill.get("price", 0)
            owned = any(sid == sk.get("id", sk) for sk in self.companion.get("offensives", []))
            owned_str = "✅ Đã học" if owned else f"💰 {price} vàng"
            embed.add_field(name=f"🎯 {name} (`{sid}`)", value=f"{desc}\n{owned_str}", inline=False)

        embed.set_footer(text="💡 Dùng /show_offensive_skills skill_id:<id> để xem chi tiết.")
        return embed

    @discord.ui.button(label="◀️", style=discord.ButtonStyle.gray)
    async def prev_button(self, interaction: discord.Interaction, button: Button):
        if self.page > 0:
            self.page -= 1
            self.next_button.disabled = False
            if self.page == 0:
                self.prev_button.disabled = True
            embed = self.get_page_embed()
            await interaction.response.edit_message(embed=embed, view=self)

    @discord.ui.button(label="▶️", style=discord.ButtonStyle.gray)
    async def next_button(self, interaction: discord.Interaction, button: Button):
        if self.page < self.max_page:
            self.page += 1
            self.prev_button.disabled = False
            if self.page == self.max_page:
                self.next_button.disabled = True
            embed = self.get_page_embed()
            await interaction.response.edit_message(embed=embed, view=self)


@tree.command(name="show_offensive_skills", description="Xem kỹ năng chủ động mà đồng hành có thể học.")
@app_commands.describe(
    type_filter="Lọc theo loại: phys, magic, support",
    skill_id="ID kỹ năng để xem chi tiết và học"
)
async def show_offensive_skills(interaction: discord.Interaction, type_filter: str = None, skill_id: str = None):
    user_id = str(interaction.user.id)
    load_players()

    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật.", ephemeral=True)
        return

    player = players[user_id]
    companion = get_battle_companion(player)

    if not companion:
        await interaction.response.send_message("⚔️ Bạn chưa chọn đồng hành ra trận.", ephemeral=True)
        return

    # 👉 Load kỹ năng từ cả 2 file
    skills = load_companion_skills()  # bạn nên gộp cả normal + unique trong hàm này

    # ✅ Nếu cung cấp skill_id → xem chi tiết
    if skill_id:
        skill = skills.get(skill_id)
        if not skill or not is_offensive_skill(skill):
            await interaction.response.send_message("❌ Không tìm thấy kỹ năng chủ động với ID đó.", ephemeral=True)
            return

        embed = discord.Embed(
            title=f"📘 Chi tiết kỹ năng: {skill['name']}",
            description=skill.get("desc", "Không có mô tả."),
            color=discord.Color.orange()
        )
        embed.add_field(name="ID", value=skill_id, inline=True)
        embed.add_field(name="Loại", value=skill.get("type", "unknown"), inline=True)
        embed.add_field(name="Tốn", value=f"{skill.get('price', 0)} vàng", inline=True)
        if "scale" in skill:
            embed.add_field(name="Tỉ lệ sát thương", value=f"{int(skill['scale'] * 100)}%", inline=True)
        if "mana_cost" in skill:
            embed.add_field(name="Tiêu hao Mana", value=str(skill["mana_cost"]), inline=True)
        if "stamina_cost" in skill:
            embed.add_field(name="Tiêu hao Stamina", value=str(skill["stamina_cost"]), inline=True)

        # Kiểm tra đã học chưa
        owned = any(skill_id == sk.get("id", sk) for sk in companion.get("offensives", []))
        if owned:
            await interaction.response.send_message("✅ Đồng hành đã học kỹ năng này.", embed=embed, ephemeral=True)
        elif len(companion.get("offensives", [])) >= 3:
            await interaction.response.send_message("⚠️ Đồng hành đã học tối đa 3 kỹ năng chủ động.", embed=embed, ephemeral=True)
        elif player["gold"] < skill.get("price", 0):
            await interaction.response.send_message(f"💰 Cần {skill['price']} vàng để học kỹ năng này.", embed=embed, ephemeral=True)
        else:
            view = LearnOffensiveButton(skill_id, skill["name"])
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        return

    # ✅ Nếu không có skill_id → tạo phân trang
    filtered_skills = {
        sid: s for sid, s in skills.items()
        if is_offensive_skill(s) and (type_filter is None or s["type"] == type_filter.lower())
    }

    if not filtered_skills:
        await interaction.response.send_message("❌ Không tìm thấy kỹ năng phù hợp.", ephemeral=True)
        return

    paginator = OffensiveSkillPaginator(interaction, companion, player, filtered_skills, type_filter)
    embed = paginator.get_page_embed()
    await interaction.response.send_message(embed=embed, view=paginator, ephemeral=True)

class BattleTowerView(View):
    def __init__(self, uid):
        super().__init__(timeout=None)
        self.uid = uid

        # Thêm 4 nút kỹ năng (giả định ID kỹ năng là "skill_1" -> "skill_4")
        for i in range(1, 5):
            self.add_item(SkillButton(label=f"Kỹ năng {i}", skill_id=f"skill_{i}", uid=uid))

        # Nút xem thông tin boss
        self.add_item(InfoButton(uid))

        # Nút bỏ cuộc
        self.add_item(SurrenderButton(uid))


class SkillButton(Button):
    def __init__(self, label, skill_id, uid):
        super().__init__(label=label, style=discord.ButtonStyle.primary, row=0)
        self.skill_id = skill_id
        self.uid = uid

    async def callback(self, interaction: discord.Interaction):
        await use_skill_in_battle_tower(interaction, self.skill_id)


class InfoButton(Button):
    def __init__(self, uid):
        super().__init__(label="🔍 Xem thông tin boss", style=discord.ButtonStyle.secondary, row=1)
        self.uid = uid
    async def callback(self, interaction: discord.Interaction):
        boss = players[self.uid].get("battle_tower_boss")
        if not boss:
            await interaction.response.send_message("❌ Không có boss nào đang hoạt động.", ephemeral=True)
            return

        # Tính cấp
        base_str = boss.get("str", 0)
        base_dex = boss.get("dex", 0)
        base_int = boss.get("int", 0)
        base_vit = boss.get("vit", 0)
        total_stats = base_str + base_dex + base_int + base_vit
        level = total_stats

        msg = f"👹 **{boss['name']}** — {boss['current_hp']} / {boss['max_hp']} HP, cấp {level}\n"

        def classify(val):
            percent = val / total_stats if total_stats else 0
            if percent >= 0.35:
                return "Cao"
            elif percent >= 0.25:
                return "Trung bình"
            else:
                return "Thấp"

        msg += f"🟥 Sức mạnh: {classify(base_str)}\n"
        msg += f"🟦 Trí tuệ: {classify(base_int)}\n"
        msg += f"🟩 Nhanh nhẹn: {classify(base_dex)}\n"
        msg += f"🟨 Thể lực: {classify(base_vit)}\n"
        # ✨ Buff/debuff đang hoạt động
        buffs = boss.get("active_buffs", [])
        if buffs:
            msg += "\n\n✨ **Hiệu ứng đang hoạt động:**"
            for buff in buffs:
                icon = "🟢" if buff["amount"] > 0 else "🔻"
                amt = f"{buff['amount']}%" if buff.get("is_percent", False) else str(buff["amount"])
                msg += f"\n{icon} `{buff['stat']}` ({amt}, còn {buff['duration']} lượt)"
        else:
            msg += "\n\n✨ Không có hiệu ứng nào."

        await interaction.response.send_message(msg, ephemeral=True)


class SurrenderButton(Button):
    def __init__(self, uid):
        super().__init__(label="❌ Bỏ cuộc", style=discord.ButtonStyle.danger, row=1)
        self.uid = uid

    async def callback(self, interaction: discord.Interaction):
        player = players.get(self.uid)
        if not player or "battle_tower_boss" not in player:
            await interaction.response.send_message("❌ Không có boss nào đang hoạt động.", ephemeral=True)
            return

        # Xóa boss
        del player["battle_tower_boss"]

        # Khởi tạo highest_challenge_level nếu chưa có
        current_level = player.get("challenge_level", 1)
        player["highest_challenge_level"] = max(player.get("highest_challenge_level", 1), current_level)

        # Giảm challenge_level nếu > 10
        if current_level > 10:
            player["challenge_level"] = current_level - 10
            await interaction.response.send_message(
                f"🏳️ Bạn đã bỏ cuộc. Boss đã biến mất.\n📉 **Tầng thử thách bị giảm xuống còn {player['challenge_level']}**.",
                ephemeral=True
            )
        else:
            await interaction.response.send_message("🏳️ Bạn đã bỏ cuộc. Boss đã biến mất.", ephemeral=True)

        save_players()

@tree.command(name="challenge", description="Thử thách tầng Battle Tower hiện tại.")
async def challenge(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    player = players[uid]
    if player.get("hp", 0) <= 0:
        await interaction.response.send_message("💀 Bạn đã bị hạ gục! Hãy hồi sinh trước khi tiếp tục thử thách.", ephemeral=True)
        return
    floor = player.get("challenge_level", 1)

    # Tạo boss mới cho người chơi
    boss = create_battle_tower_boss(floor)
    player["battle_tower_boss"] = boss  # Gắn boss chỉ riêng cho người chơi

    # Tạo view nút kỹ năng
    view = BattleTowerView(uid)

    await interaction.response.send_message(
        f"🏯 **Tầng {floor}** - Bạn đang đối đầu với **{boss['name']}**!\n"
        f"❤️ HP Boss: {boss.get('hp', boss['max_hp'])}\n"
        f"⚔️ Bạn hãy chọn kỹ năng tấn công!",
        view=view, ephemeral=True
    )
    save_players()

# Nhóm lệnh /rank
rank_group = app_commands.Group(name="rank", description="Xem bảng xếp hạng")

@rank_group.command(name="tower", description="🏯 Xem bảng xếp hạng Battle Tower")
async def rank_tower(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    top10, full_leaderboard = get_challenge_leaderboard(players)

    if not top10:
        await interaction.response.send_message("❗ Không có người chơi nào trong bảng xếp hạng Battle Tower.")
        return

    medals = ["🥇", "🥈", "🥉"]
    embed = discord.Embed(
        title="🏰 BẢNG XẾP HẠNG BATTLE TOWER",
        description="Ai sẽ là người chạm tới đỉnh cao của tòa tháp thử thách?",
        color=0xFFD700
    )

    for idx, entry in enumerate(top10):
        name = entry["name"]
        level = entry["level"]
        rank = medals[idx] if idx < len(medals) else f"#{idx + 1}"
        embed.add_field(
            name=f"{rank}  {name}",
            value=f"Tầng: **{level}**",
            inline=False
        )

    user_rank = next((i for i, p in enumerate(full_leaderboard) if p["uid"] == uid), None)
    if user_rank is not None and user_rank >= 10:
        player_data = full_leaderboard[user_rank]
        embed.add_field(
            name="📌 Vị trí của bạn",
            value=f"#{user_rank + 1}  **{player_data['name']}** — Tầng: **{player_data['level']}**",
            inline=False
        )

    await interaction.response.send_message(embed=embed)


@rank_group.command(name="level", description="📈 Xem bảng xếp hạng cấp độ người chơi")
async def rank_level(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    leaderboard = sorted(
        [{"uid": k, "name": v["name"], "level": v.get("level", 1)} for k, v in players.items()],
        key=lambda x: x["level"],
        reverse=True
    )
    top10 = leaderboard[:10]

    embed = discord.Embed(
        title="📊 BẢNG XẾP HẠNG CẤP ĐỘ",
        description="Những người chơi có cấp độ cao nhất",
        color=0x00BFFF
    )

    medals = ["🥇", "🥈", "🥉"]
    for idx, entry in enumerate(top10):
        name = entry["name"]
        level = entry["level"]
        rank = medals[idx] if idx < len(medals) else f"#{idx + 1}"
        embed.add_field(
            name=f"{rank}  {name}",
            value=f"Cấp độ: **{level}**",
            inline=False
        )

    user_rank = next((i for i, p in enumerate(leaderboard) if p["uid"] == uid), None)
    if user_rank is not None and user_rank >= 10:
        player_data = leaderboard[user_rank]
        embed.add_field(
            name="📌 Vị trí của bạn",
            value=f"#{user_rank + 1}  **{player_data['name']}** — Cấp độ: **{player_data['level']}**",
            inline=False
        )

    await interaction.response.send_message(embed=embed)

# Đăng ký nhóm lệnh
tree.add_command(rank_group)


@tree.command(name="companion_skill_order", description="Sắp xếp lại thứ tự kỹ năng chủ động của đồng hành ra trận.")
async def companion_skill_order(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    load_players()
    player = players.get(user_id)

    if not player:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    companion = player.get("battle_companion", {}).get("data")
    if not companion:
        await interaction.response.send_message("⚠️ Bạn chưa chọn đồng hành nào ra trận.", ephemeral=True)
        return

    if not companion.get("offensives"):
        await interaction.response.send_message("⚠️ Đồng hành này không có kỹ năng chủ động nào để sắp xếp.", ephemeral=True)
        return

    view = SkillOrderSelectView(user_id, companion)
    embed = discord.Embed(
        title="🔀 Sắp xếp lại thứ tự kỹ năng chủ động",
        description="Thứ tự kỹ năng sẽ ảnh hưởng đến cách đồng hành chọn kỹ năng khi ra trận.",
        color=discord.Color.green()
    )
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class SkillOrderSelectView(discord.ui.View):
    def __init__(self, user_id, companion):
        super().__init__(timeout=60)
        self.user_id = user_id
        self.companion = companion

        self.skill_select = SkillOrderSelect(user_id, companion)
        self.add_item(self.skill_select)

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        return str(interaction.user.id) == self.user_id
class SkillOrderSelect(discord.ui.Select):
    def __init__(self, user_id, companion):
        self.user_id = user_id
        self.companion = companion

        # Nạp cả kỹ năng thường và đặc trưng
        with open("companionskills.json", "r", encoding="utf-8") as f1, \
             open("companion_uniqueskills.json", "r", encoding="utf-8") as f2:
            skills = json.load(f1)
            skills.update(json.load(f2))  # Gộp lại

        options = []
        for skill in companion.get("offensives", []):
            skill_id = skill["id"] if isinstance(skill, dict) else skill
            s = skills.get(skill_id, {})
            options.append(discord.SelectOption(
                label=s.get("name", skill_id),
                description=s.get("desc", "")[:80],
                value=skill_id
            ))

        super().__init__(
            placeholder="🌀 Chọn kỹ năng theo thứ tự ưu tiên...",
            min_values=len(options),
            max_values=len(options),
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.user_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        new_order = self.values

        # Nếu skill đang là dict, ta giữ nguyên kiểu
        for i, skill in enumerate(self.companion["offensives"]):
            is_dict = isinstance(skill, dict)
            self.companion["offensives"][i] = {"id": new_order[i]} if is_dict else new_order[i]

        save_players()
        await interaction.response.send_message(
            "✅ Đã cập nhật lại thứ tự kỹ năng chủ động!", ephemeral=True
        )

async def use_skill_in_battle_tower(interaction, skill_id):
    uid = str(interaction.user.id)
    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return
    if "battle_tower_boss" not in player or not player["battle_tower_boss"]:
        await interaction.response.send_message("❌ Không có boss trong Battle Tower.", ephemeral=True)
        return

    slot = int(skill_id.split("_")[-1])  # skill_1 -> 1
    await handle_skill_use(interaction, slot, player, boss=player["battle_tower_boss"]
)

@tree.command(name="team_create", description="Tạo một tổ đội mới.")
async def team_create(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    player = players.get(user_id)

    if not player:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    if player.get("team_id"):
        await interaction.response.send_message("⚠️ Bạn đã ở trong một tổ đội rồi!", ephemeral=True)
        return

    team_id = f"team_{user_id}"
    teams[team_id] = {"leader": user_id, "members": [user_id]}
    player["team_id"] = team_id

    save_players()
    await interaction.response.send_message("✅ Đã tạo tổ đội mới!", ephemeral=True)

@tree.command(name="team_join", description="Tham gia tổ đội của người được đề cập.")
@app_commands.describe(target="Người bạn muốn tham gia tổ đội cùng")
async def team_join(interaction: discord.Interaction, target: discord.Member):
    user_id = str(interaction.user.id)
    target_id = str(target.id)

    if user_id == target_id:
        await interaction.response.send_message("❗ Không thể tham gia tổ đội của chính bạn!", ephemeral=True)
        return

    player = players.get(user_id)
    target_player = players.get(target_id)

    if not player or not target_player:
        await interaction.response.send_message("❌ Không tìm thấy người chơi!", ephemeral=True)
        return

    if player.get("team_id"):
        await interaction.response.send_message("⚠️ Bạn đã trong một tổ đội!", ephemeral=True)
        return

    team_id = target_player.get("team_id")
    if not team_id or team_id not in teams:
        await interaction.response.send_message("❌ Người đó không có tổ đội để tham gia!", ephemeral=True)
        return

    if len(teams[team_id]["members"]) >= 5:
        await interaction.response.send_message("⚠️ Tổ đội đã đủ 5 người!", ephemeral=True)
        return

    teams[team_id]["members"].append(user_id)
    player["team_id"] = team_id
    save_players()

    await interaction.response.send_message(f"✅ Bạn đã tham gia tổ đội của **{target.display_name}**!", ephemeral=True)

@tree.command(name="team_leave", description="Rời khỏi tổ đội.")
async def team_leave(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    player = players.get(user_id)

    if not player or not player.get("team_id"):
        await interaction.response.send_message("⚠️ Bạn không đang ở trong tổ đội!", ephemeral=True)
        return

    team_id = player["team_id"]
    team = teams.get(team_id)

    if not team:
        player["team_id"] = None
        await interaction.response.send_message("❗ Dữ liệu tổ đội bị lỗi, đã xóa liên kết.", ephemeral=True)
        return

    team["members"].remove(user_id)
    player["team_id"] = None

    # Nếu là leader hoặc còn 1 người → giải tán team
    if user_id == team["leader"] or len(team["members"]) <= 1:
        for pid in team["members"]:
            if pid in players:
                players[pid]["team_id"] = None
        del teams[team_id]
        await interaction.response.send_message("📤 Tổ đội đã bị giải tán!", ephemeral=True)
    else:
        await interaction.response.send_message("✅ Bạn đã rời khỏi tổ đội!", ephemeral=True)

    save_players()

@tree.command(name="team_info", description="Xem thông tin tổ đội của bạn.")
async def team_info(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    player = players.get(user_id)

    if not player or not player.get("team_id"):
        await interaction.response.send_message("⚠️ Bạn không trong tổ đội nào.", ephemeral=True)
        return

    team_id = player["team_id"]
    team = teams.get(team_id)

    if not team:
        await interaction.response.send_message("❗ Không tìm thấy thông tin tổ đội.", ephemeral=True)
        return

    member_names = []
    for pid in team["members"]:
        member = players.get(pid)
        if member:
            name = member["name"]
            if pid == team["leader"]:
                name += " 👑"
            member_names.append(name)

    embed = discord.Embed(title="👥 Tổ Đội", color=discord.Color.green())
    embed.add_field(name="Thành viên", value="\n".join(member_names), inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

from discord.ui import View, Button

@tree.command(name="team_invite", description="Mời người chơi khác vào tổ đội của bạn.")
@app_commands.describe(target="Người bạn muốn mời")
async def team_invite(interaction: discord.Interaction, target: discord.Member):
    inviter_id = str(interaction.user.id)
    target_id = str(target.id)

    if inviter_id == target_id:
        await interaction.response.send_message("❗ Bạn không thể mời chính mình!", ephemeral=True)
        return

    inviter = players.get(inviter_id)
    target_player = players.get(target_id)

    if not inviter or not target_player:
        await interaction.response.send_message("❌ Không tìm thấy người chơi!", ephemeral=True)
        return

    team_id = inviter.get("team_id")
    if not team_id or team_id not in teams:
        await interaction.response.send_message("⚠️ Bạn chưa có tổ đội để mời người khác!", ephemeral=True)
        return

    if inviter_id != teams[team_id]["leader"]:
        await interaction.response.send_message("⚠️ Chỉ đội trưởng mới có thể mời người khác!", ephemeral=True)
        return

    if target_player.get("team_id"):
        await interaction.response.send_message("⚠️ Người này đã ở trong tổ đội khác!", ephemeral=True)
        return

    if len(teams[team_id]["members"]) >= 5:
        await interaction.response.send_message("⚠️ Tổ đội đã đủ 5 người!", ephemeral=True)
        return

    class AcceptInviteButton(Button):
        def __init__(self):
            super().__init__(label="✅ Chấp nhận lời mời", style=discord.ButtonStyle.green)

        async def callback(self, button_interaction: discord.Interaction):
            if button_interaction.user.id != target.id:
                await button_interaction.response.send_message("❗ Bạn không phải người được mời!", ephemeral=True)
                return

            if target_player.get("team_id"):
                await button_interaction.response.send_message("⚠️ Bạn đã vào tổ đội khác!", ephemeral=True)
                return

            teams[team_id]["members"].append(target_id)
            target_player["team_id"] = team_id
            save_players()

            await button_interaction.response.edit_message(content=f"🎉 **{target.display_name}** đã tham gia tổ đội!", view=None)
            await interaction.followup.send(f"✅ **{target.display_name}** đã chấp nhận lời mời!", ephemeral=True)

    view = View(timeout=60)
    view.add_item(AcceptInviteButton())

    await interaction.response.send_message(
        content=f"📩 **{interaction.user.display_name}** mời {target.mention} tham gia tổ đội!",
        view=view
    )

@tree.command(name="summongodlike", description="Triệu hồi boss thần thoại theo cấp độ.")
@app_commands.describe(level="Cấp độ boss (ví dụ: 90, 120,...)")
async def summongodlike(interaction: discord.Interaction, level: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    
    # Kiểm tra có trong team không
    team_id = p.get("team_id")
    if not team_id or team_id not in teams or uid not in teams[team_id]["members"]:
        await interaction.response.send_message("❗ Bạn cần phải tham gia một tổ đội trước.", ephemeral=True)
        return

    # Chỉ cho phép các cấp độ nhất định
    valid_levels = [90, 120]
    if level not in valid_levels:
        await interaction.response.send_message(f"❗ Chỉ có thể triệu hồi boss các cấp sau: {valid_levels}", ephemeral=True)
        return

    # Tìm cuộn trong túi
    scroll_id = f"summon_scroll_{level}"
    inv = p.get("inventory", [])
    scroll_index = next((i for i, item in enumerate(inv) if item.get("item_id") == scroll_id), -1)
    if scroll_index == -1:
        await interaction.response.send_message(f"❗ Bạn không có **Cuộn Triệu Hồi Boss {level}** trong túi đồ.", ephemeral=True)
        return

    # Load boss dữ liệu
    try:
        with open("ultra_godlike.json", "r", encoding="utf-8") as f:
            boss_list = json.load(f)
    except:
        await interaction.response.send_message("❌ Lỗi khi tải dữ liệu boss.", ephemeral=True)
        return

    boss_raw = next((b for b in boss_list if b.get("level") == level), None)
    if not boss_raw:
        await interaction.response.send_message(f"❌ Không tìm thấy boss cấp {level}.", ephemeral=True)
        return

    boss_stats = calculate_boss_attributes_full(boss_raw)

    # Kiểm tra boss team đã tồn tại chưa
    team_boss_key = f"team_{team_id}_boss"
    if team_boss_key in battles:
        await interaction.response.send_message("⚠️ Tổ đội của bạn đã có boss đang tồn tại.", ephemeral=True)
        return

    # Tạo boss object giống spawn_boss
    boss_obj = {
        "id": boss_raw["id"],
        "name": boss_raw["name"],
        "max_hp": boss_stats["max_hp"],
        "current_hp": boss_stats["max_hp"],
        "xp": boss_raw["xp"],
        "gold": boss_raw["gold"],
        "atk_type": boss_raw.get("atk_type", "physical"),
        "str": boss_raw.get("str", 0),
        "dex": boss_raw.get("dex", 0),
        "int": boss_raw.get("int", 0),
        "vit": boss_raw.get("vit", 0),
        "hit_by": {},
        "hp_by": {mem: boss_stats["max_hp"] for mem in teams[team_id]["members"]},
        "drops": boss_raw.get("drops", []),
        "buffs": boss_raw.get("buffs", []),
        "debuffs": boss_raw.get("debuffs", []),
        "team_id": team_id,
        "type": "godlike",
        "participants": list(teams[team_id]["members"]),
        "log": [],
        "turn": None
    }

    battles[team_boss_key] = {
        "boss": boss_obj,
        "stats": boss_stats
    }

    # Trừ cuộn
    if inv[scroll_index].get("amount", 1) > 1:
        inv[scroll_index]["amount"] -= 1
    else:
        del inv[scroll_index]
    save_players()
    leader_id = teams[team_id].get("leader")
    leader_name = players.get(leader_id, {}).get("name", "Không rõ")
    # Gửi Embed thông báo boss xuất hiện
    embed = discord.Embed(
        title=f"⚠️ Tổ đội của **{leader_name}** đã triệu hồi Boss: {boss_obj['name']}",
        description=(
            f"**Loại tấn công:** {boss_obj['atk_type'].capitalize()}\n"
            f"Dùng lệnh `/skill` để bắt đầu chiến đấu!"
        ),
        color=discord.Color.dark_red()
    )
    embed.set_footer(text="Chỉ các thành viên trong đội có thể tham chiến.")

    await interaction.response.send_message(embed=embed)

@tree.command(name="help", description="Xem danh sách lệnh và hướng dẫn chơi")
async def help_command(interaction: discord.Interaction):
    embed = discord.Embed(
        title="📜 PHONG VÂN TRUYỆN: THỜI ĐẠI MỚI 0.9.2 BETA",
        description="**Hướng Dẫn & Danh Sách Lệnh**",
        color=discord.Color.gold()
    )

    embed.add_field(
        name="🔰 Nhân vật",
        value=(
            "`/register` – Tạo nhân vật mới\n"
            "`/profile` – Xem thông tin nhân vật\n"
            "`/addpoints` – Phân điểm thuộc tính\n"
            "`/chooseclass` – Chuyển nghề\n"
            "`/rest` – Nghỉ ngơi, hồi đầy máu/mana/stamina\n"
        ),
        inline=False
    )

    embed.add_field(
        name="🎒 Vật phẩm & Trang bị",
        value=(
            "`/inventory` – Xem kho đồ\n"
            "`/equip` – Trang bị một món đồ\n"
            "`/unequip` – Gỡ trang bị\n"
            "`/equipment` – Xem trang bị đang mặc\n"
            "`/inspect` – Xem thông tin vật phẩm\n"
            "`/dismantle` – Phân giải trang bị\n"
        ),
        inline=False
    )

    embed.add_field(
        name="📘 Kỹ năng",
        value=(
            "`/skills` – Xem kỹ năng có thể học\n"
            "`/learn` – Học kỹ năng mới\n"
            "`/equip_skill` – Trang bị kỹ năng\n"
            "`/unequip_skill` – Gỡ kỹ năng\n"
            "`/passives_list` – Kỹ năng bị động theo class\n"
            "`/learnpassive` – Học kỹ năng bị động\n"
            "`/passives` – Xem kỹ năng bị động đã học\n"
        ),
        inline=False
    )

    embed.add_field(
        name="⚔️ Chiến đấu",
        value=(
            "`/duel` – Thách đấu người chơi\n"
            "`/boss` – Chiến boss\n"
            "`/skill` – Dùng kỹ năng\n"
            "`/useitem` – Dùng vật phẩm\n"
            "`/challenge` – Tháp Thử Thách\n"
            "`/hero_challenge` – Khiêu chiến Anh Hùng\n"
            "`/wanted` – Bảng truy nã\n"
            "`/team` – Các lệnh lập đội như team_create, team_join, team_invite, team_leave\n"
        ),
        inline=False
    )

    embed.add_field(
        name="🧬 Đồng hành",
        value=(
            "`/summon` – Triệu hồi đồng hành\n"
            "`/companions` – Xem danh sách đồng hành\n"
            "`/companion_info` – Chi tiết đồng hành\n"
            "`/companion_battle_info` – Thông tin đồng hành ra trận\n"
            "`/companion_learnable_passives` – Kỹ năng bị động có thể học\n"
            "`/show_offensive_skills` – Kỹ năng chủ động có thể học\n"
            "`/companion_skill_order` – Thứ tự dùng kỹ năng\n"
        ),
        inline=False
    )

    embed.add_field(
        name="🏪 Chợ Giao Dịch",
        value=(
            "`/market_sell` – Đăng bán trang bị\n"
            "`/market_browse` – Xem vật phẩm đang bán\n"
            "`/market_buy` – Mua vật phẩm\n"
            "`/market_mine` – Xem hàng người chơi đã bán\n"
            "`/market_remove` – Gỡ hàng đã bán\n"
        ),
        inline=False
    )

    embed.add_field(
        name="💬 Khác",
        value=(
            "`/gamble` – Thử vận may\n"
            "`/rank` – Bảng xếp hạng\n"
            "`/tutorial` – Hướng dẫn chơi\n"
            "`/library` – Thư viện\n"
            "`/help` – Hướng dẫn và danh sách lệnh\n"
        ),
        inline=False
    )

    await interaction.response.send_message(embed=embed, ephemeral=True)

@tree.command(name="class_info", description="Xem thông tin các class hiện có trong game")
async def class_info(interaction: discord.Interaction):
    embed = discord.Embed(
        title="📚 Thông Tin Các Nghề Nghiệp (Class)",
        description="Danh sách các class hiện có trong game:",
        color=discord.Color.gold()
    )

    classes = {
        "warrior": "⚔️ **Chiến Binh** – Tăng sức mạnh, sát thương vật lý cao, chống chịu tốt.",
        "mage": "🔮 **Pháp Sư** – Gây sát thương phép mạnh, sử dụng mana, tầm đánh xa.",
        "rogue": "🗡️ **Sát Thủ** – Tốc độ cao, chí mạng lớn, né tránh linh hoạt.",
        "paladin": "🛡️ **Thánh Hiệp Sĩ** – Sinh tồn bền bỉ, khiên và phản đòn, tạo aggro, cùng với niềm tin thần thánh.",
        "pathfinder": "🧭 **Người Dẫn Đường** – Cân bằng, kỹ năng đa dạng, thích nghi nhanh.",
        "oracle": "🔮 **Tiên Tri** – Hỗ trợ, hồi phục, khống chế và kháng phép tốt.",
        "archer": "🏹 **Xạ Thủ** – Tầm xa, chính xác cao, tốc độ bắn lớn.",
        "wuxia": "🌀 **Hiệp Khách** – Phong cách kiếm hiệp, nhanh nhẹn, chém liên hoàn.",
        "xianxia": "☯️ **Tu Chân** – Tâm pháp nội lực, công phép, cảm nhận mạnh.",
        "jiangwu": "🐉 **Võ Tướng** – Cường công thương, vượt lên tuyến đầu, sát thương vật lý + phản công mạnh.",
        "dancer": "💃 **Vũ Công** – Linh hoạt, né tránh cao, tấn công nhanh, tăng cơ hội tránh đòn.",
        "hunter": "🎯 **Thợ Săn** – Kỹ năng vũ khí tầm xa, thích ứng linh hoạt, kiểm soát chiến trường.",
        "cleric": "⛪ **Mục Sư** – Sử dụng đức tin để hồi máu, ban phước và thanh tẩy đồng đội, hỗ trợ mạnh trong tổ đội."
    }

    for key, desc in classes.items():
        embed.add_field(name=key.upper(), value=desc, inline=False)

    embed.set_footer(text="Dùng /chooseclass để chuyển class.")
    await interaction.response.send_message(embed=embed, ephemeral=True)

CHALLENGE_COSTS = {
    "easy": {"gold": 20000, "gem": 10},
    "hard": {"gold": 80000, "gem": 50},
    "chaos": {"gold": 0, "gem": 0}  # Chi phí cho độ khó Hỗn Chiến
}

class HeroChallengeView(View):
    def __init__(self, uid):
        super().__init__(timeout=60)
        self.uid = uid

    @discord.ui.button(label="🟢 Khiêu Chiến (Dễ)", style=discord.ButtonStyle.green, custom_id="challenge_easy")
    async def challenge_easy(self, interaction: Interaction, button: Button):
        await handle_challenge_click(interaction, difficulty="easy")

    @discord.ui.button(label="🔴 Khiêu Chiến (Khó)", style=discord.ButtonStyle.danger, custom_id="challenge_hard")
    async def challenge_hard(self, interaction: Interaction, button: Button):
        await handle_challenge_click(interaction, difficulty="hard")

    @discord.ui.button(label="⚡ Khiêu Chiến (Hỗn Chiến)", style=discord.ButtonStyle.blurple, custom_id="challenge_chaos")
    async def challenge_chaos(self, interaction: Interaction, button: Button):
        uid = str(interaction.user.id)
        player = players.get(uid)
        team_id = player.get("team_id")

        if not team_id or team_id not in teams:
            await interaction.response.send_message("❗ Bạn phải ở trong một tổ đội để tham gia độ khó Hỗn Chiến!", ephemeral=True)
            return

        if uid != teams[team_id]["leader"]:
            await interaction.response.send_message("❗ Chỉ đội trưởng mới có thể bắt đầu khiêu chiến Hỗn Chiến!", ephemeral=True)
            return

        team = teams[team_id]
        #if len(team["members"]) < 2:
            #await interaction.response.send_message("❗ Tổ đội cần ít nhất 2 thành viên để tham gia Hỗn Chiến!", ephemeral=True)
            #return

        # Tạo giao diện yêu cầu đồng ý từ các thành viên
        view = TeamConfirmView(team_id, difficulty="chaos", interaction=interaction)
        member_mentions = [f"<@{pid}>" for pid in team["members"]]
        await interaction.response.send_message(
            f"📩 **{interaction.user.display_name}** muốn bắt đầu khiêu chiến Hỗn Chiến!\n"
            f"Chi phí: {CHALLENGE_COSTS['chaos']['gold']:,} vàng, {CHALLENGE_COSTS['chaos']['gem']} gem mỗi người.\n"
            f"Thành viên: {' '.join(member_mentions)}\n"
            f"🕒 Vui lòng xác nhận trong 60 giây!",
            view=view,
            ephemeral=False
        )
    @discord.ui.button(label="🛍️ Đổi Danh Vọng", style=discord.ButtonStyle.secondary, custom_id="challenge_shop")
    async def challenge_shop(self, interaction: Interaction, button: Button):
        uid = str(interaction.user.id)
        player = players.get(uid)

        if not player:
            await interaction.response.send_message("❗ Không tìm thấy người chơi.", ephemeral=True)
            return

        fame = player.get("fame", 0)
        fameshop = load_fame_shop()
        equipment_lib = EQUIPMENT_LIBRARY  # ⬅️ Thư viện trang bị tên thật

        embed = discord.Embed(
            title="🏪 Shop Danh Vọng",
            description="Dùng danh vọng để đổi vật phẩm hiếm.",
            color=discord.Color.purple()
        )
        embed.set_footer(text=f"🏅 Danh vọng hiện tại: {fame}")

        view = View(timeout=60)

        for key, item in fameshop.items():
            display_name = item.get("name")
            if item["type"] == "equip":
                equip_data = equipment_lib.get(key)
                display_name = equip_data["name"] if equip_data else key

            embed.add_field(
                name=f"🔹 {display_name} — {item['price']} danh vọng",
                value=item.get("desc", "Không có mô tả.") if "desc" in item else f"(Trang bị: {key})",
                inline=False
            )

            # Add mua button cho mỗi item
            buy_button = Button(label=f"Đổi {display_name}", style=discord.ButtonStyle.success, custom_id=f"buy_{key}")
            async def make_callback(item_id):
                async def callback(inner_interaction: Interaction):
                    await handle_fame_purchase(inner_interaction, item_id)
                return callback
            buy_button.callback = await make_callback(key)
            view.add_item(buy_button)

        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
    @discord.ui.button(label="🔥 Shop Hỗn Chiến", style=discord.ButtonStyle.grey, custom_id="chaos_fame_shop")
    async def chaos_fame_shop(self, interaction: Interaction, button: Button):
        uid = str(interaction.user.id)
        player = players.get(uid)

        if not player:
            await interaction.response.send_message("❗ Không tìm thấy người chơi.", ephemeral=True)
            return

        inv = player.get("inventory", [])
        chaos_fame_entry = next((i for i in inv if i.get("item_id") == "chaos_fame"), None)
        chaos_fame = chaos_fame_entry["amount"] if chaos_fame_entry else 0

        chaos_shop = load_chaos_fameshop()
        equipment_lib = EQUIPMENT_LIBRARY

        embed = discord.Embed(
            title="🔥 Shop Danh Vọng Hỗn Chiến",
            description="Dùng danh vọng hỗn chiến để đổi vật phẩm đặc biệt từ hỗn chiến.",
            color=discord.Color.dark_red()
        )
        embed.set_footer(text=f"🌪️ Danh vọng hỗn chiến hiện có: {chaos_fame}")

        view = View(timeout=60)

        for key, item in chaos_shop.items():
            display_name = item.get("name")
            if item["type"] == "equip":
                equip_data = equipment_lib.get(key)
                display_name = equip_data["name"] if equip_data else key

            embed.add_field(
                name=f"🔸 {display_name} — {item['price']} danh vọng",
                value=f"Trang bị: {equip_data.get('slot', '???')} {WEAPON_TYPE_LABELS_VI.get(equip_data['weapon_type'], '???') if equip_data.get('slot', '???') == 'weapon' else ''}",
                inline=False
            )

            buy_button = Button(label=f"Đổi {display_name}", style=discord.ButtonStyle.primary, custom_id=f"chaos_buy_{key}")
            async def make_callback(item_id):
                async def callback(inner_interaction: Interaction):
                    await handle_chaos_fame_purchase(inner_interaction, item_id)
                return callback
            buy_button.callback = await make_callback(key)
            view.add_item(buy_button)

        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class TeamConfirmView(View):
    def __init__(self, team_id, difficulty, interaction):
        super().__init__(timeout=60)
        self.team_id = team_id
        self.difficulty = difficulty
        self.confirmed = set()
        self.interaction = interaction

    @discord.ui.button(label="✅ Đồng ý", style=discord.ButtonStyle.green)
    async def confirm_button(self, interaction: Interaction, button: Button):
        uid = str(interaction.user.id)
        team = teams.get(self.team_id)
        cost = CHALLENGE_COSTS[self.difficulty]

        if uid not in team["members"]:
            await interaction.response.send_message("❗ Bạn không phải thành viên của tổ đội này!", ephemeral=True)
            return

        player = players.get(uid)
        if player["gold"] < cost["gold"] or player["gem"] < cost["gem"]:
            await interaction.response.send_message("❗ Bạn không đủ tài nguyên để tham gia!", ephemeral=True)
            return

        self.confirmed.add(uid)
        await interaction.response.send_message(f"✅ **{interaction.user.display_name}** đã đồng ý!", ephemeral=True)

        if len(self.confirmed) == len(team["members"]):
            # Tất cả thành viên đã đồng ý, trừ tài nguyên và bắt đầu khiêu chiến
            for pid in team["members"]:
                player = players.get(pid)
                player["gold"] -= cost["gold"]
                player["gem"] -= cost["gem"]
                player["challenge_state"] = {
                    "level": 1,
                    "win_count": 0,
                    "difficulty": self.difficulty,
                    "active": True,
                    "team_id": self.team_id
                }
            save_players()

            await interaction.message.edit(
                content="✅ Tất cả thành viên đã đồng ý! Khiêu chiến Hỗn Chiến bắt đầu!",
                view=None
            )
            await start_team_hero_battle(interaction, team, self.team_id)
            self.stop()
        else:
            await interaction.message.edit(
                content=f"📩 Đang chờ xác nhận: {len(self.confirmed)}/{len(team['members'])} thành viên đã đồng ý."
            )

    async def on_timeout(self):
        if len(self.confirmed) < len(teams[self.team_id]["members"]):
            await self.interaction.followup.send("⏰ Hết thời gian xác nhận, khiêu chiến bị hủy!", ephemeral=False)
            self.stop()

async def handle_fame_purchase(interaction: Interaction, item_id: str, quantity: int = 1):
    from rpgbotequipment import give_equipment, give_item

    uid = str(interaction.user.id)
    player = players.get(uid)
    fameshop = load_fame_shop()

    item = fameshop.get(item_id)
    if not item:
        await interaction.response.send_message("❗ Vật phẩm không tồn tại.", ephemeral=True)
        return

    fame = player.get("fame", 0)
    total_price = item["price"] * quantity

    if fame < total_price:
        await interaction.response.send_message("❗ Không đủ danh vọng để đổi vật phẩm này.", ephemeral=True)
        return

    player["fame"] -= total_price

    msg = ""
    if item["type"] == "equip":
        for _ in range(quantity):
            new_equipment = {
                "type": "equip",
                "item_id": item_id,
                "rarity": item.get("rarity", "uncommon"),
                "power": item.get("power", 1),
                "identify_count": 1,
                "unlocked": True,
                "level": 0,
                "bonus": item.get("bonus", {}),
                "slot": item.get("slot", "armor")
            }
            msg += give_equipment(players, uid, new_equipment) + "\n"
    else:
        msg = give_item(players, uid, item_id, quantity)

    await interaction.response.send_message(f"✅ Đổi vật phẩm thành công!\n{msg.strip()}", ephemeral=True)

async def handle_chaos_fame_purchase(interaction: Interaction, item_id: str, quantity: int = 1):
    from rpgbotequipment import give_equipment, give_item

    uid = str(interaction.user.id)
    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    fameshop = load_chaos_fameshop()
    shop_item = fameshop.get(item_id)
    if not shop_item:
        await interaction.response.send_message("❗ Vật phẩm không tồn tại trong shop hỗn chiến.", ephemeral=True)
        return

    inv = player.setdefault("inventory", [])

    # Tìm chaos_fame trong inventory
    cf_entry = next((e for e in inv if e.get("item_id") == "chaos_fame"), None)
    owned_cf = cf_entry["amount"] if cf_entry else 0
    total_price = shop_item["price"] * quantity

    if owned_cf < total_price:
        await interaction.response.send_message("❗ Không đủ danh vọng để đổi vật phẩm này.", ephemeral=True)
        return

    # Trừ chaos_fame
    cf_entry["amount"] -= total_price
    if cf_entry["amount"] <= 0:
        inv.remove(cf_entry)

    # Bắt đầu trao thưởng
    msg_lines = []
    if shop_item["type"] == "equip":
        for _ in range(quantity):
            new_eq = {
                "type": "equip",
                "item_id": item_id,
                "rarity": shop_item.get("rarity", "uncommon"),
                "power": shop_item.get("power", 1),
                "durability": shop_item.get("durability", 100),
                "identified": False,
                "unlocked": True,
                "level": 0,
                "bonus": shop_item.get("bonus", {}),
            }
            # give_equipment trả về chuỗi thông báo đã thêm
            msg_lines.append(give_equipment(players, uid, new_eq))
    else:
        # give_item sẽ thêm vào inventory (nếu cùng item_id thì cộng amount)
        msg_lines.append(give_item(players, uid, item_id, quantity))

    await interaction.response.send_message(
        "✅ Đổi thành công!\n" + "\n".join(msg_lines),
        ephemeral=True
    )


@tree.command(name="hero_challenge", description="Tham gia khiêu chiến anh hùng")
async def hero_challenge(interaction: Interaction):
    uid = str(interaction.user.id)
    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa tạo nhân vật.", ephemeral=True)
        return

    embed = Embed(
        title="🏆 Khiêu Chiến Anh Hùng",
        description=(
            "**Thử thách anh hùng từ chiều không gian khác!**\n"
            "- Thắng 5 ải liên tiếp để hoàn thành.\n"
            "- Đối thủ là những hero huyền thoại với chỉ số ngẫu nhiên.\n"
            "- Phần thưởng hấp dẫn khi vượt qua!"
        ),
        color=discord.Color.gold()
    )
    embed.add_field(name="🔹 Ải Dễ", value="• Tốn: 20,000 vàng & 10 gem", inline=True)
    embed.add_field(name="🔸 Ải Khó", value="• Tốn: 80,000 vàng & 50 gem", inline=True)
    embed.add_field(name="⚡ Ải Hỗn Chiến", value="• Tốn: 150,000 vàng & 100 gem (yêu cầu tổ đội)", inline=True)
    embed.set_footer(text="Bạn có thể bỏ cuộc bất kỳ lúc nào!")
    view = HeroChallengeView(uid)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

async def handle_challenge_click(interaction: Interaction, difficulty: str):
    uid = str(interaction.user.id)
    player = players.get(uid)
    cost = CHALLENGE_COSTS[difficulty]

    if not player:
        await interaction.response.send_message("❗ Không tìm thấy người chơi.", ephemeral=True)
        return

    if difficulty != "chaos":
        if player["gold"] < cost["gold"] or player["gem"] < cost["gem"]:
            await interaction.response.send_message("❗ Không đủ tài nguyên để khiêu chiến.", ephemeral=True)
            return

        player["gold"] -= cost["gold"]
        player["gem"] -= cost["gem"]

        # Reset trạng thái khiêu chiến mới
        player["challenge_state"] = {
            "level": 1,
            "win_count": 0,
            "difficulty": difficulty,
            "active": True
        }

        await interaction.response.send_message(
            f"🔥 Bạn đã bắt đầu **khiêu chiến anh hùng ({'DỄ' if difficulty == 'easy' else 'KHÓ'})**!\n"
            f"Hãy sẵn sàng đối mặt với đối thủ đầu tiên!",
            ephemeral=True
        )
        await start_hero_battle(interaction, player)
    else:
        # Độ khó Hỗn Chiến được xử lý trong HeroChallengeView
        pass

def load_heroes():
    with open("heroes.json", "r", encoding="utf-8") as f:
        return json.load(f)

def get_turn_order(player, companion, hero):
    entities = []
    
    # Thêm người chơi
    if player and player.get("hp", 0) > 0:
        player_stats = calculate_attributes(player)
        entities.append(("player", player, player_stats.get("speed", 10)))
    
    # Thêm đồng hành
    if companion:
        companion_data = companion.get("data") if isinstance(companion, dict) and "data" in companion else companion
        if companion_data and companion_data.get("hp", 0) > 0:
            companion_stats = calculate_companion_full_stats(companion_data)
            entities.append(("companion", companion_data, companion_stats.get("speed", 10)))
        else:
            print(f"Warning: Companion is invalid or dead: {companion_data}")
    
    # Thêm hero (đối thủ)
    if hero and hero.get("hp", 0) > 0:
        hero_stats = calculate_attributes(hero)
        entities.append(("hero", hero, hero_stats.get("speed", 10)))
    
    # Sắp xếp theo tốc độ (giảm dần)
    entities.sort(key=lambda x: x[2], reverse=True)
    return entities

async def start_hero_battle(interaction, player):
    """Khởi tạo trận đấu với hero"""
    uid = str(interaction.user.id)
    heroes = load_heroes()
    difficulty = player.get("challenge_state", {}).get("difficulty", "easy")
    
    # Chọn hero theo độ khó
    candidates = [h for h in heroes if h.get("level", 0) < 200] if difficulty == "easy" else [h for h in heroes if h.get("level", 0) >= 300]
    if not candidates:
        await interaction.followup.send("❗ Không tìm thấy hero phù hợp cho độ khó này.", ephemeral=True)
        return

    hero = copy.deepcopy(random.choice(candidates))
    hero["stats"] = calculate_attributes(hero)
    hero["hp"] = hero["stats"]["max_hp"]
    hero["mana"] = hero["stats"]["mana"]
    hero["stamina"] = hero["stats"]["stamina"]
    hero["name"] = hero.get("name", "???")
    hero["type"] = "hero"
    print(f"Initialized hero: {hero['name']}, HP: {hero['hp']}, Max HP: {hero['stats']['max_hp']}")
    player["current_opponent"] = hero
    companion = player.get("battle_companion", {}).get("data")
    if companion:
        companion["stats"] = calculate_attributes(companion)
        companion["hp"] = companion["stats"]["max_hp"]
        companion["mana"] = companion["stats"]["mana"]
        companion["stamina"] = companion["stats"]["stamina"]

    challenge = player.get("challenge_state")
    win_count = challenge.get("win_count", 0) if challenge else 0

    embed = discord.Embed(
        title=f"⚔️ Ải {win_count + 1}: Hero xuất hiện!",
        description=(
            f"**{hero['name']}** đã bước ra chiến trường.\n\n"
            f"• ❤️ HP: {hero['hp']:,}\n"
            f"• 🧬 Class: {hero.get('class', '???')}\n"
            f"• ⚔️ Chuẩn bị chiến đấu!"
        ),
        color=discord.Color.red()
    )
    await interaction.followup.send(embed=embed, ephemeral=True)

    # Bắt đầu vòng lặp chiến đấu
    await process_battle_turns(interaction, player, companion, hero)

async def process_battle_turns(interaction, player, companion, hero):
    """Xử lý vòng lặp chiến đấu theo lượt"""
    while player.get("hp", 0) > 0 and hero.get("hp", 0) > 0:
        turn_order = get_turn_order(player, companion, hero)
        for entity_type, entity, _ in turn_order:
            if entity_type == "player":
                await send_turn_view(interaction, player, hero, is_player_turn=True)
                return
            elif entity_type == "companion":
                msg = await companion_attack(companion, hero, player)
                await interaction.followup.send(msg, ephemeral=True)
            elif entity_type == "hero":
                msg = await hero_turn(interaction, hero, player, companion)
                await interaction.followup.send(msg, ephemeral=True)

            # Kiểm tra kết thúc trận đấu
            if hero["hp"] <= 0:
                await handle_victory(interaction, player, hero)
                return
            if player.get("hp", 0) <= 0:
                await interaction.followup.send(f"💀 **{player['name']}** đã bị hạ gục!", ephemeral=True)
                player["challenge_state"]["active"] = False
                return
        await asyncio.sleep(5)

async def handle_turn_based_skill_use(interaction, player, hero, slot, team_targets=None):
    """Xử lý lượt người chơi chọn kỹ năng"""
    await interaction.response.defer()
    challenge = player.get("challenge_state")
    if not challenge:
        await interaction.followup.send("❗ Khiêu chiến đã kết thúc hoặc chưa bắt đầu.", ephemeral=True)
        return

    skills = player.get("equipped_skills", [None] * 4)
    print (slot)
    skill_id = skills[slot - 1]
    if not skill_id:
        await interaction.followup.send("❗ Slot kỹ năng trống.", ephemeral=True)
        return

    skill = skills_data.get(skill_id)
    if not skill:
        await interaction.followup.send(f"❗ Kỹ năng **{skill_id}** không tồn tại.", ephemeral=True)
        return

    companion = player.get("battle_companion", {}).get("data")
    msg = await process_turn(interaction, player, hero, companion, is_player=True, slot=slot, team_targets=team_targets)
    await interaction.followup.send(msg, ephemeral=False)

    # Lấy hero_team từ current_opponent
    team_id = challenge.get("team_id")
    hero_team = player["current_opponent"] if team_id else [player["current_opponent"]]

    if all(h["hp"] <= 0 for h in hero_team):
        if team_id:
            await handle_team_victory(interaction, teams[team_id], hero_team, team_id)
        else:
            await handle_victory(interaction, player, hero_team[0])
        return
    if player["hp"] <= 0:
        await interaction.followup.send(f"💀 **{player['name']}** đã bị hạ gục!", ephemeral=False)
        player["challenge_state"]["active"] = False
        if team_id:
            if all(players.get(pid, {}).get("hp", 0) <= 0 for pid in teams[team_id]["members"]):
                for pid in teams[team_id]["members"]:
                    players.get(pid)["challenge_state"]["active"] = False
                await interaction.followup.send("💀 Toàn bộ tổ đội đã bị hạ gục!", ephemeral=False)
        return

    if team_id:
        await process_team_battle_turns(interaction, teams[team_id], hero_team, team_id)
    else:
        await process_battle_turns(interaction, player, companion, hero_team[0])

with open("companions.json", "r", encoding="utf-8") as f:
    companion_catalog = json.load(f)

async def process_turn(interaction, attacker, target=None, owner=None, is_player=False, slot=None, team_targets=None):
    """Xử lý lượt tấn công của một thực thể (player, companion hoặc hero)"""
    if not attacker or (not target and not team_targets):
        return "⚠️ Thực thể hoặc mục tiêu không hợp lệ!"

    companion_classes = {"Striker", "Guardian", "Sage", "Sensate"}
    target_class = attacker.get("class")
    if target_class in companion_classes:
        stats = calculate_companion_full_stats(attacker)
    else:
        stats = calculate_attributes(attacker)
    if not stats:
        return f"⚠️ Lỗi: Không tìm thấy chỉ số cho **{attacker.get('name', 'Unknown')}**!"

    if attacker.get("hp", 0) <= 0:
        return f"💀 **{attacker.get('name', 'Unknown')}** đã bị hạ gục!"

    # Xác định mục tiêu
    targets = team_targets if team_targets else [target]
    if not any(t.get("hp", 0) > 0 for t in targets):
        return f"⚰️ Không còn mục tiêu để tấn công!"

    # Lấy kỹ năng
    skills = attacker.get("equipped_skills", []) if is_player else attacker.get("offensives", [])
    chosen_skill = None
    msg = f"✨ **{attacker['name']}** "

    if is_player and slot is not None:
        skill_id = skills[slot - 1]
        if not skill_id:
            return "❗ Slot kỹ năng trống!"
        chosen_skill = skills_data.get(skill_id)
        if not chosen_skill:
            return f"❗ Kỹ năng **{skill_id}** không tồn tại!"
    elif skills:
        skill_index = attacker.get("skill_index", 0)
        for offset in range(len(skills)):
            i = (skill_index + offset) % len(skills)
            skill_id = skills[i] if isinstance(skills[i], str) else skills[i].get("id")
            skill_data = skills_data.get(skill_id)
            if not skill_data:
                continue
            if skill_data.get("type") == "magic" and attacker.get("mana", 0) < skill_data.get("mana_cost", 0):
                continue
            if skill_data.get("type") == "phys" and attacker.get("stamina", 0) < skill_data.get("stamina_cost", 0):
                continue
            chosen_skill = skill_data
            attacker["skill_index"] = (i + 1) % len(skills)
            break

    # Kiểm tra vũ khí cho người chơi
    if is_player:
        equipped_weapon = attacker.get("equipped_items", {}).get("weapon", {})
        weapon_id = equipped_weapon.get("item_id")
        weapon_data = EQUIPMENT_LIBRARY.get(weapon_id, {})
        current_weapon_type = weapon_data.get("weapon_type", None)
        if chosen_skill and chosen_skill.get("weapon_type", "any") != "any" and chosen_skill["weapon_type"] != current_weapon_type:
            return f"❗ Kỹ năng yêu cầu vũ khí **{chosen_skill['weapon_type']}**, bạn đang dùng **{current_weapon_type or 'không rõ'}**."
        if chosen_skill and chosen_skill.get("weapon_type") == "revolver":
            ammo = attacker.get("c_ammo", 0)
            if ammo < 1:
                return "❗ Không còn đạn."

    # Xử lý kỹ năng hỗ trợ (buff/heal)
    if chosen_skill and chosen_skill["type"] == "support":
        if is_player and chosen_skill.get("aoe") and attacker.get("team_id"):
            team_id = attacker["team_id"]
            team_members = [p for p in players.values() if p.get("team_id") == team_id and p.get("hp", 0) > 0]
        else:
            team_members = [attacker]

        faith = stats.get("faith", 0) if attacker.get("class") in ("cleric", "paladin") else 0
        if attacker.get("mana", 0) < chosen_skill.get("mana_cost", 0):
            return f"❗ Không đủ mana để sử dụng **{chosen_skill['name']}**!"
        attacker["mana"] -= chosen_skill.get("mana_cost", 0)

        total_buff_msgs = []
        for member in team_members:
            if not member:
                continue
            target_stats = calculate_attributes(member)
            member.setdefault("active_buffs", [])
            buff_msgs = []

            for buff in chosen_skill.get("support", []):
                stat = buff["stat"]
                orig_amt = buff["amount"]
                amt = orig_amt * (1 + faith * 0.0001)
                is_percent = buff.get("is_percent", False)
                duration = buff.get("duration", 1)

                if stat == "revive":
                    if member.get("hp", 0) > 0:
                        buff_msgs.append(f"⚠️ {member['name']} đang sống, không thể hồi sinh!")
                    else:
                        revived = 1000
                        member["hp"] = revived
                        buff_msgs.append(f"✨ {member['name']} hồi sinh với {revived} HP!")
                    continue
                if member.get("hp", 0) <= 0:
                    buff_msgs.append(f"💀 {member['name']} đã gục, không nhận hiệu ứng **{stat}**.")
                    continue

                if stat == "hp":
                    healed = int(target_stats["max_hp"] * amt / 100) if is_percent else int(amt)
                    member["hp"] = min(target_stats["max_hp"], member.get("hp", target_stats["max_hp"]) + healed)
                    buff_msgs.append(f"💚 Hồi {healed} HP")
                elif stat == "mana":
                    recovered = int(target_stats["mana"] * amt / 100) if is_percent else int(amt)
                    member["mana"] = min(target_stats["mana"], member.get("mana", target_stats["mana"]) + recovered)
                    buff_msgs.append(f"🔋 Hồi {recovered} mana")
                elif stat == "stamina":
                    recovered = int(target_stats["stamina"] * amt / 100) if is_percent else int(amt)
                    member["stamina"] = min(target_stats["stamina"], member.get("stamina", target_stats["stamina"]) + recovered)
                    buff_msgs.append(f"🔋 Hồi {recovered} thể lực")
                elif stat == "ammo_refill":
                    member["c_ammo"] = 6
                    buff_msgs.append(f"🔫 Nạp đầy 6 đạn")
                else:
                    buff_data = {"stat": stat, "amount": amt, "is_percent": is_percent, "duration": duration}
                    member["active_buffs"].append(buff_data)
                    label = EFFECT_LABELS_VI.get(stat, stat)
                    buff_msgs.append(f"{label}+{amt}{'%' if is_percent else ''} ({duration} lượt)")

                    companion_info = member.get("battle_companion")
                    if companion_info:
                        companion = companion_info.get("data")
                        if companion and companion.get("hp", calculate_companion_full_stats(companion)["max_hp"]) > 0:
                            companion.setdefault("active_buffs", []).append(buff_data.copy())
                            buff_msgs.append(f"🐾 Companion **{companion.get('name', '???')}** nhận {label}")

            if buff_msgs:
                total_buff_msgs.append(f"🔹 **{member['name']}**: {', '.join(buff_msgs)}")

        if is_player and attacker.get("class") in ("cleric", "paladin") and len(team_members) > 1:
            attacker["bonus_faith"] = attacker.get("bonus_faith", 0) + 10

        msg += f"dùng **{chosen_skill['name']}**:\n✨ Hiệu ứng:\n" + "\n".join(total_buff_msgs)
        reduce_active_buffs(attacker)
        attacker["stamina"] = min(stats["stamina"], attacker.get("stamina", stats["stamina"]) + 50 + stats.get("stamina_regen", 0))
        attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + stats.get("mana_regen", 0))
        attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + stats.get("hp_regen", 0))
        if is_player and "weapon" in attacker.get("equipped_items", {}):
            attacker["equipped_items"]["weapon"]["durability"] = max(
                0, attacker["equipped_items"]["weapon"].get("durability", 100) - 2
            )
            if attacker["equipped_items"]["weapon"]["durability"] <= 50:
                msg += f"\n⚠️ Vũ khí sắp hỏng! ({attacker['equipped_items']['weapon']['durability']} độ bền)"
        return msg

    # Xử lý tấn công
    if not chosen_skill:
        msg += "tấn công thường:\n"
        base_dmg = stats["phys_atk"]
    else:
        msg += f"dùng **{chosen_skill['name']}**:\n"
        if chosen_skill.get("type") == "phys" and attacker.get("stamina", 0) < chosen_skill.get("stamina_cost", 0):
            return f"❗ Không đủ thể lực để sử dụng **{chosen_skill['name']}**!"
        if chosen_skill.get("type") in ("magic", "true") and attacker.get("mana", 0) < chosen_skill.get("mana_cost", 0):
            return f"❗ Không đủ mana để sử dụng **{chosen_skill['name']}**!"
        if chosen_skill.get("type") == "phys":
            attacker["stamina"] -= chosen_skill.get("stamina_cost", 0)
        else:
            attacker["mana"] -= chosen_skill.get("mana_cost", 0)
        base_dmg = stats["faith" if chosen_skill["type"] == "true" else "phys_atk" if chosen_skill["type"] == "phys" else "magic_atk"] * chosen_skill.get("scale", 1.0)
        base_dmg *= (stats.get("weapon_damage", 0) / 100)
    # Xử lý kỹ năng buff
    buff_msgs = []
    if chosen_skill and "support" in chosen_skill:
        attacker.setdefault("active_buffs", [])
        for buff in chosen_skill["support"]:
            stat = buff["stat"]
            amt = buff["amount"]
            is_percent = buff.get("is_percent", False)
            duration = buff.get("duration", 1)
            if stat == "hp":
                healed = int(stats["max_hp"] * amt / 100) if is_percent else int(amt)
                attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + healed)
                buff_msgs.append(f"💚 Hồi {healed} HP")
            elif stat == "mana":
                recovered = int(stats["mana"] * amt / 100) if is_percent else int(amt)
                attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + recovered)
                buff_msgs.append(f"🔋 Hồi {recovered} mana")
            else:
                attacker["active_buffs"].append({"stat": stat, "amount": amt, "is_percent": is_percent, "duration": duration})
                label = EFFECT_LABELS_VI.get(stat, stat)
                buff_msgs.append(f"{label}+{amt}{'%' if is_percent else ''} ({duration} lượt)")
        stats = calculate_attributes(attacker)  # Cập nhật lại stats sau buff

    # Tấn công các mục tiêu
    total_dmg = 0
    crit_count = 0
    hit_count = 0
    debuff_msgs = []
    attack_times = int(stats.get("attack_count", 1))
    base_acc = stats.get("accuracy", 100)

    for t in targets:
        if t.get("hp", 0) <= 0:
            continue
        print(t["hp"])
        companion_classes = {"Striker", "Guardian", "Sage", "Sensate"}
        target_class = t.get("class")
        if target_class in companion_classes:
            target_stats = calculate_companion_full_stats(t)
            print(t["hp"])
        else:
            target_stats = calculate_attributes(t)

        target_eva = target_stats.get("evasion", 0)

        target_dmg = 0
        target_crit_count = 0
        target_hit_count = 0
        for _ in range(attack_times):
            hit_chance = base_acc / (base_acc + target_eva) if base_acc + target_eva > 0 else 1.0
            if random.random() > hit_chance:
                target_eva *= 0.9
                continue
            target_hit_count += 1
            is_crit = random.random() < stats.get("crit_rate", 0) / 100 if chosen_skill and chosen_skill["type"] == "phys" else False
            if is_crit:
                target_crit_count += 1
            dmg = int(base_dmg * (stats.get("crit_dmg", 1.5) if is_crit else 1))
            target_dmg += dmg
        hit_count += target_hit_count
        crit_count += target_crit_count

        # Tính giảm sát thương
        if not chosen_skill or chosen_skill["type"] != "true":
            reduction = calculate_damage_reduction(
                target_stats["phys_def" if not chosen_skill or chosen_skill["type"] == "phys" else "magic_def"],
                stats.get("phys_pen" if not chosen_skill or chosen_skill["type"] == "phys" else "magic_pen", 0)
            )
            final_dmg = int(target_dmg * (1 - reduction))
        else:
            final_dmg = int(target_dmg)
    
        # Xử lý khiên phép
        barrier = target_stats.get("magic_barrier", 0)
        if barrier > 0:
            if final_dmg <= barrier:
                target_stats["magic_barrier"] -= final_dmg
                buff_msgs.append(f"🛡️ Khiên phép của **{t['name']}** hấp thụ hết ({target_stats['magic_barrier']} còn)")
                final_dmg = 0
            else:
                target_stats["magic_barrier"] = 0
                final_dmg -= barrier
                buff_msgs.append(f"🛡️ Khiên phép của **{t['name']}** bị phá!")
        final_dmg = min(t["hp"], final_dmg)
        t["hp"] -= final_dmg
        total_dmg += final_dmg
        msg += f"🗡️ Gây {final_dmg:,} sát thương lên **{t['name']}**! (❤️ {t['hp']:,} còn)\n"
        if t['hp'] <= 0:
            msg += f"☠️ **{t['name']}** đã bị á hự!\n"
        # Xử lý debuff
        if chosen_skill and "debuff" in chosen_skill:
            t.setdefault("active_buffs", [])
            for debuff in chosen_skill["debuff"]:
                effect_res = target_stats.get("effect_res", 1)
                effect_pierce = stats.get("effect_pierce", 0)
                chance = (effect_res * (1 - (effect_pierce * 0.001))) / 100
                if random.random() < chance:
                    debuff_msgs.append(f"🛡️ **{t['name']}** kháng **{EFFECT_LABELS_VI.get(debuff['stat'], debuff['stat'])}**")
                    continue
                t["active_buffs"].append({
                    "stat": debuff["stat"],
                    "amount": debuff["amount"],
                    "is_percent": debuff.get("is_percent", False),
                    "duration": debuff.get("duration", 1),
                    "source_uid": attacker.get("uid") if is_player else None
                })
                label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
                debuff_msgs.append(f"{label}{debuff['amount']} ({debuff['duration']} lượt)")

    if total_dmg <= 0:
        msg += f"🗡️ Tấn công đã bị né hết!\n"

    # Xử lý lifesteal và manasteal
    lifesteal = int(total_dmg * stats.get("lifesteal_percent", 0) / 100)
    manasteal = int(total_dmg * stats.get("manasteal_percent", 0) / 100)
    if lifesteal > 0:
        msg += f"❤️ Hút {lifesteal} HP\n"
        attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + lifesteal)
    if manasteal > 0:
        msg += f"💠 Hút {manasteal} mana\n"
        attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + manasteal)

    # Xử lý sát thương từ debuff
    for t in targets:
        if t.get("hp", 0) <= 0:
            continue
        companion_classes = {"Striker", "Guardian", "Sage", "Sensate"}
        target_class = t.get("class")
        if target_class in companion_classes:
            target_stats = calculate_companion_full_stats(t)
        else:
            target_stats = calculate_attributes(t)

        total_hp_loss = 0
        for buff in t.get("active_buffs", []):
            if buff["stat"] == "hp":
                amt = buff["amount"]
                is_percent = buff.get("is_percent", False)
                source_uid = buff.get("source_uid")
                sen_limit = -999999 if not source_uid or source_uid not in players else calculate_attributes(players[source_uid]).get("damage_overtime", 250)
                hp_loss = max(int(target_stats["max_hp"] * amt / 100) if is_percent else int(amt), -sen_limit)
                total_hp_loss += hp_loss
        if total_hp_loss < 0:
            t["hp"] += total_hp_loss
            msg += f"☠️ **{t['name']}** mất {abs(total_hp_loss)} HP từ debuff!\n"

    # Cập nhật tài nguyên và độ bền vũ khí
    attacker["stamina"] = min(stats["stamina"], attacker.get("stamina", stats["stamina"]) + 50 + stats.get("stamina_regen", 0))
    attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + stats.get("mana_regen", 0))
    attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + stats.get("hp_regen", 0))
    reduce_active_buffs(attacker)
    if is_player and "weapon" in attacker.get("equipped_items", {}):
        attacker["equipped_items"]["weapon"]["durability"] = max(
            0, attacker["equipped_items"]["weapon"].get("durability", 100) - 2
        )
        if attacker["equipped_items"]["weapon"]["durability"] <= 50:
            msg += f"\n⚠️ Vũ khí sắp hỏng! ({attacker['equipped_items']['weapon']['durability']} độ bền)"
    if is_player and chosen_skill and chosen_skill.get("weapon_type") == "revolver":
        attacker["c_ammo"] -= 1

    return msg

async def companion_attack(companion, boss, owner, team=None):
    """Xử lý lượt tấn công của đồng hành"""
    if not companion or companion.get("hp", 0) <= 0:
        return f"💀 Đồng hành **{companion.get('name', 'Unknown')}** đã bị hạ gục!"

    companion_stats = calculate_companion_full_stats(companion)
    companion_with_stats = companion.copy()
    companion_with_stats["stats"] = companion_stats

    # Chọn kỹ năng cho companion
    skills = companion.get("offensives", [])
    chosen_skill = None
    if skills:
        skill_index = companion.get("skill_index", 0)
        for offset in range(len(skills)):
            i = (skill_index + offset) % len(skills)
            skill_id = skills[i].get("id") if isinstance(skills[i], dict) else skills[i]
            skill_data = skills_data.get(skill_id)
            if not skill_data:
                continue
            if skill_data.get("type") == "magic" and companion.get("mana", 0) < skill_data.get("mana_cost", 0):
                continue
            if skill_data.get("type") == "phys" and companion.get("stamina", 0) < skill_data.get("stamina_cost", 0):
                continue
            chosen_skill = skill_data
            companion["skill_index"] = (i + 1) % len(skills)
            break

    # Xử lý kỹ năng AOE
    team_targets = team if chosen_skill and chosen_skill.get("aoe", False) and team else None
    return await process_turn(None, attacker=companion_with_stats, target=boss, owner=owner, is_player=False, team_targets=team_targets)

async def hero_turn(interaction, hero, player, companion):
    """Xử lý lượt của hero"""
    print(f"Hero turn: {hero['name']}, HP: {hero['hp']}")
    if hero["hp"] <= 0:
        print(f"Hero dead: {hero['name']}, HP: {hero['hp']}")
        return f"💀 **{hero['name']}** đã bị hạ gục!"
    
    target = select_target_by_aggro(player, companion)
    if not target:
        print(f"No valid target for {hero['name']}")
        return f"❗ **{hero['name']}** không có mục tiêu để tấn công!"
    
    msg = await process_turn(interaction, attacker=hero, target=target, is_player=False)
    return msg

def select_target_by_aggro(player, companion):
    """Chọn mục tiêu dựa trên aggro của player và companion"""
    if player.get("hp", 0) <= 0 and companion.get("hp", 0) <= 0:
        return None  # Không có mục tiêu
    if player.get("hp", 0) <= 0:
        return companion  # Chỉ companion còn sống
    if companion.get("hp", 0) <= 0:
        return player  # Chỉ player còn sống

    # Tính xác suất dựa trên aggro
    player_aggro = player["stats"].get("aggro", 100)
    companion_aggro = calculate_companion_full_stats(companion).get("aggro", 100)
    total_aggro = player_aggro + companion_aggro
    if total_aggro == 0:
        return player  # Mặc định chọn player nếu aggro bằng 0
    player_probability = player_aggro / total_aggro
    if random.random() < player_probability:
        return player
    return companion

async def handle_victory(interaction, player, hero):
    """Xử lý chiến thắng ải"""
    challenge = player.get("challenge_state")
    challenge["win_count"] += 1
    embed = discord.Embed(
        title="🏆 Ải Hoàn Thành!",
        description=f"Bạn đã đánh bại **{hero['name']}**!",
        color=discord.Color.green()
    )
    embed.add_field(name="Ải hiện tại", value=f"{challenge['win_count']} / 5", inline=False)

    if challenge["win_count"] >= 5:
        difficulty = challenge.get("difficulty", "easy")
        reward_gem = 20 if difficulty == "easy" else 80
        reward_fame = 10 if difficulty == "easy" else 60
        player["gem"] += reward_gem
        player["fame"] = player.get("fame", 0) + reward_fame
        player["challenge_state"]["active"] = False
        del player["challenge_state"]
        embed = discord.Embed(
            title="🎉 Hoàn Thành Khiêu Chiến Anh Hùng!",
            description="Bạn đã vượt qua cả 5 ải và chứng minh được sức mạnh của mình!",
            color=discord.Color.gold()
        )
        embed.add_field(name="💎 Phần thưởng", value=f"{reward_gem} gem", inline=True)
        embed.add_field(name="🏅 Danh vọng", value=f"{reward_fame} điểm", inline=True)
        embed.set_footer(text="Hãy thử lại ở độ khó cao hơn để có phần thưởng hấp dẫn hơn!")
        await interaction.followup.send(embed=embed, ephemeral=True)
        return

    await interaction.followup.send(embed=embed, view=NextStageView(player), ephemeral=True)

async def start_hero_battle(interaction, player):
    uid = str(interaction.user.id)
    heroes = load_heroes()
    
    difficulty = player.get("challenge_state", {}).get("difficulty", "easy")

    # Chọn hero theo độ khó
    if difficulty == "easy":
        candidates = [h for h in heroes if h.get("level", 0) < 200]
    else:
        candidates = [h for h in heroes if h.get("level", 0) >= 300]

    if not candidates:
        await interaction.followup.send("❗ Không tìm thấy hero phù hợp cho độ khó này.")
        return

    hero = copy.deepcopy(random.choice(candidates))

    # Tính chỉ số đầy đủ cho hero
    hero["stats"] = calculate_attributes(hero)
    hero["hp"] = hero["stats"]["max_hp"]
    hero["mana"] = hero["stats"]["mana"]
    hero["stamina"] = hero["stats"]["stamina"]
    hero["name"] = hero.get("name", "???")
    hero["type"] = "hero"

    player["current_opponent"] = hero
    challenge = player.get("challenge_state")
    win_count = challenge.get("win_count", 0) if challenge else 0

    embed = discord.Embed(
        title=f"⚔️ Ải {win_count + 1}: Hero xuất hiện!",
        description=(
            f"**{hero['name']}** đã bước ra chiến trường.\n\n"
            f"• ❤️ HP: {hero['hp']:,}\n"
            f"• 🧬 Class: {hero.get('class', '???')}\n"
            f"• ⚔️ Chuẩn bị chiến đấu!"
        ),
        color=discord.Color.red()
    )
    if not interaction.response.is_done():
        await interaction.response.send_message(embed=embed)
    else:
        await interaction.followup.send(embed=embed)


    # Gửi giao diện chọn kỹ năng
    await send_turn_view(interaction, player, hero, is_player_turn=True)

class SkillSelectView(View):
    def __init__(self, player, hero, interaction):
        super().__init__(timeout=60)
        self.player = player
        self.hero = hero
        self.skill_buttons = []
        self.interaction = interaction  # Lưu interaction để sử dụng trong on_timeout

        skills = player.get("equipped_skills", [None] * 4)
        for i, skill_id in enumerate(skills):
            label = f"Kỹ năng {i+1}"
            disabled = not skill_id
            style = discord.ButtonStyle.primary if not disabled else discord.ButtonStyle.secondary

            button = Button(label=label, style=style, custom_id=f"skill_{i+1}", disabled=disabled)
            button.callback = self.make_skill_callback(i + 1)
            self.skill_buttons.append(button)
            self.add_item(button)

    def make_skill_callback(self, slot):
        async def callback(interaction: discord.Interaction):
            print(f"Player selected skill slot {slot}")
            self.interaction = interaction  # Lưu interaction
            await handle_turn_based_skill_use(interaction, player=self.player, hero=self.hero, slot=slot)
            self.stop()
        return callback

    @discord.ui.button(label="❌ Bỏ cuộc", style=discord.ButtonStyle.danger, row=1)
    async def surrender(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("💀 Bạn đã bỏ cuộc khỏi khiêu chiến anh hùng.", ephemeral=True)
        self.player["challenge_state"]["active"] = False
        self.stop()

    async def on_timeout(self):
        if self.player.get("hp", 0) <= 0 or self.hero.get("hp", 0) <= 0:
            return  # Trận đấu đã kết thúc, không cần xử lý
        if self.interaction:
            await self.interaction.followup.send(f"⏰ **{self.player['name']}** đã bỏ qua lượt do không chọn kỹ năng!", ephemeral=True)
        else:
            # Nếu interaction chưa được thiết lập, gửi qua channel
            channel = self.player.get("last_channel")  # Giả sử lưu last_channel trong player
            if channel:
                await channel.send(f"⏰ **{self.player['name']}** đã bỏ qua lượt do không chọn kỹ năng!")
        # Tiếp tục vòng lặp chiến đấu
        companion = self.player.get("battle_companion", {}).get("data")
        await process_battle_turns(self.interaction, self.player, companion, self.hero)

class NextStageView(View):
    def __init__(self, player):
        super().__init__(timeout=60)
        self.player = player

    @discord.ui.button(label="➡️ Tiếp tục ải kế", style=discord.ButtonStyle.success)
    async def next_stage(self, interaction: Interaction, button: Button):
        await interaction.response.defer(ephemeral=True)
        await start_hero_battle(interaction, self.player)
        self.stop()

async def send_turn_view(interaction, player, hero, is_player_turn=True):
    if player.get("hp", 0) <= 0:
        challenge = player.get("challenge_state")
        if challenge:
            challenge["active"] = False
        msg = f"💀 **{player['name']}** đã bị hạ gục và thất bại trong thử thách!"
        await interaction.followup.send(msg, ephemeral=True)
        return
    if is_player_turn:
        embed = discord.Embed(
            title=f"Lượt của {player['name']}",
            description="🧠 Hãy chọn một kỹ năng để tấn công! (Bạn có 60 giây)",
            color=discord.Color.blue()
        )
        challenge = player.get("challenge_state")
        if challenge:
            embed.set_footer(text=f"Ải hiện tại: {challenge['win_count'] + 1} / 5")
        await interaction.followup.send(embed=embed, view=SkillSelectView(player, hero, interaction), ephemeral=True)

async def start_team_hero_battle(interaction, team, team_id):
    """Khởi tạo trận đấu Hỗn Chiến với đội hero"""
    if not team or not team_id:
        await interaction.followup.send("❗ Lỗi: Thông tin tổ đội không hợp lệ!", ephemeral=True)
        return

    heroes = load_heroes()
    difficulty = "chaos"

    # Chọn 5 hero ngẫu nhiên
    candidates = [h for h in heroes if h.get("level", 0) >= 300]  # Hero mạnh cho Hỗn Chiến
    if len(candidates) < 5:
        await interaction.followup.send("❗ Không đủ hero để tạo trận Hỗn Chiến!", ephemeral=True)
        return

    selected_heroes = random.sample(candidates, 5)
    hero_team = []
    for hero in selected_heroes:
        hero_copy = copy.deepcopy(hero)
        hero_copy["stats"] = calculate_attributes(hero_copy)
        hero_copy["hp"] = int(hero_copy["stats"]["max_hp"])
        hero_copy["mana"] = hero_copy["stats"]["mana"]
        hero_copy["stamina"] = hero_copy["stats"]["stamina"]
        hero_copy["name"] = hero_copy.get("name", "???")
        hero_copy["type"] = "hero"
        hero_team.append(hero_copy)

    # Lưu đội hero vào trạng thái của đội trưởng
    leader_id = team["leader"]
    leader = players.get(leader_id)
    leader["current_opponent"] = hero_team
    challenge = leader.get("challenge_state")
    win_count = challenge.get("win_count", 0) if challenge else 0

    # Khởi tạo companion cho tất cả thành viên
    for pid in team["members"]:
        player = players.get(pid)
        companion = player.get("battle_companion", {}).get("data")
        if companion:
            companion["stats"] = calculate_companion_full_stats(companion)
            companion["hp"] = companion["stats"]["max_hp"]
            companion["mana"] = companion["stats"]["mana"]
            companion["stamina"] = companion["stats"]["stamina"]

    embed = discord.Embed(
        title=f"⚔️ Ải {win_count + 1}: Đội Hero xuất hiện!",
        description=(
            f"Đội **{len(hero_team)} hero** đã xuất hiện!\n\n" +
            "\n".join([f"• **{h['name']}** (❤️ {h['hp']:,}, 🧬 {h.get('class', '???')})" for h in hero_team]) +
            "\n⚔️ Chuẩn bị chiến đấu!"
        ),
        color=discord.Color.red()
    )
    await interaction.followup.send(embed=embed, ephemeral=False)

    # Bắt đầu vòng lặp chiến đấu
    await process_team_battle_turns(interaction, team, hero_team, team_id)

async def process_team_battle_turns(interaction, team, hero_team, team_id):
    """Xử lý vòng lặp chiến đấu cho Hỗn Chiến"""
    leader_id = team["leader"]
    leader = players.get(leader_id)

    while any(player.get("hp", 0) > 0 for pid, player in players.items() if pid in team["members"]) and any(h["hp"] > 53 for h in hero_team):
        turn_order = get_team_turn_order(team, hero_team, team_id)
        for entity_type, entity, _ in turn_order:
            if entity_type == "player":
                player = entity
                if player.get("hp", 0) > 0:
                    await send_team_turn_view(interaction, team, team_id, hero_team, player)
                    return  # Chờ người chơi chọn kỹ năng
                continue
            elif entity_type == "companion":
                companion = entity
                if companion.get("hp", 0) > 0:
                    target = select_target_by_aggro_team(hero_team, companion, is_hero=False)
                    if target:
                        owner = None
                        for pid in team["members"]:
                            p = players.get(pid)
                            if p and p.get("battle_companion", {}).get("data") == companion:
                                owner = p
                                break
                        if owner:
                            msg = await companion_attack(companion, boss=target, owner=owner, team=hero_team)
                            await interaction.channel.send(msg)
                            await asyncio.sleep(5)
            elif entity_type == "hero":
                hero = entity
                if hero.get("hp", 0) > 0:
                    target = select_target_by_aggro_team(team["members"], hero, is_hero=True)
                    if target:
                        msg = await hero_team_turn(interaction, hero, team["members"], team_id)
                        await interaction.channel.send(msg)
                        await asyncio.sleep(5)
            # Kiểm tra kết thúc trận đấu
            if all(h["hp"] <= 0 for h in hero_team):
                await handle_team_victory(interaction, team, hero_team, team_id)
                return
            if all(players.get(pid, {}).get("hp", 0) <= 0 for pid in team["members"]):
                await interaction.channel.send(f"💀 **Tổ đội** đã bị hạ gục!")
                for pid in team["members"]:
                    player = players.get(pid)
                    player["challenge_state"]["active"] = False
                save_players()
                return
        await asyncio.sleep(5)

def get_team_turn_order(team, hero_team, hero_team_id):
    """Xác định thứ tự lượt cho đội người chơi và đội hero"""
    entities = []
    for pid in team["members"]:
        player = players.get(pid)
        if player and player.get("hp", 0) > 0:
            player_stats = calculate_attributes(player)
            entities.append(("player", player, player_stats.get("speed", 10)))

        companion = player.get("battle_companion", {}).get("data")
        if companion and companion.get("hp", 0) > 0:
            companion_stats = calculate_companion_full_stats(companion)
            entities.append(("companion", companion, companion_stats.get("speed", 10)))

    for hero in hero_team:
        if hero.get("hp", 0) > 0:
            hero_stats = calculate_attributes(hero)
            entities.append(("hero", hero, hero_stats.get("speed", 10)))

    entities.sort(key=lambda x: x[2], reverse=True)
    for e in entities:
       print(f"Type: {e[0]}, Name: {e[1].get('name', '???')}, Speed: {e[2]}")
    return entities

async def hero_team_turn(interaction, hero, members, team_id):
    """Xử lý lượt của hero trong trận Hỗn Chiến với đội người chơi"""
    if hero.get("hp", 0) <= 0:
        print(f"Hero dead: {hero['name']}, HP: {hero.get('hp', 0)}")
        return f"💀 **{hero['name']}** đã bị hạ gục!"

    # Tạo danh sách mục tiêu (chỉ chứa dictionary player và companion còn sống)
    targets = []

    for member_id in members:
        player = players.get(member_id)
        if player and player.get("hp", 0) > 0:
            targets.append(member_id)

    if not targets:
        print(f"No valid targets found for {hero['name']}")
        return f"❗ **{hero['name']}** không có mục tiêu để tấn công!"

    # Chọn kỹ năng cho hero
    skills = hero.get("offensives", [])
    chosen_skill = None
    if skills:
        skill_index = hero.get("skill_index", 0)
        for offset in range(len(skills)):
            i = (skill_index + offset) % len(skills)
            skill_id = skills[i].get("id") if isinstance(skills[i], dict) else skills[i]
            skill_data = skills_data.get(skill_id)
            if not skill_data:
                continue
            if skill_data.get("type") == "magic" and hero.get("mana", 0) < skill_data.get("mana_cost", 0):
                continue
            if skill_data.get("type") == "phys" and hero.get("stamina", 0) < skill_data.get("stamina_cost", 0):
                continue
            chosen_skill = skill_data
            hero["skill_index"] = (i + 1) % len(skills)
            break

    # Chọn mục tiêu
    target = select_target_by_aggro_team(targets, hero, is_hero=True)
    if not target:
        print(f"No valid target selected for {hero['name']}")
        return f"❗ **{hero['name']}** không có mục tiêu để tấn công!"

    # Xử lý kỹ năng AOE
    team_targets = targets if chosen_skill and chosen_skill.get("aoe", False) else None
    msg = await process_turn(interaction, attacker=hero, target=target, is_player=False, team_targets=team_targets)
    return msg

def select_target_by_aggro_team(targets, attacker, is_hero=False):
    """Chọn mục tiêu dựa trên aggro trong trận Hỗn Chiến"""
    valid_targets = []
    total_aggro = 0

    if is_hero:
        # Hero chọn mục tiêu từ đội người chơi
        for pid in targets:
            player = players.get(pid)
            if player and player.get("hp", 0) > 0:
                stats = calculate_attributes(player)
                aggro = stats.get("aggro", 100)
                valid_targets.append((player, aggro))
                total_aggro += aggro
            companion = player.get("battle_companion", {}).get("data")
            if companion and companion.get("hp", 0) > 0:
                companion_stats = calculate_companion_full_stats(companion)
                aggro = companion_stats.get("aggro", 100)
                valid_targets.append((companion, aggro))
                total_aggro += aggro
    else:
        # Companion hoặc player chọn mục tiêu từ đội hero
        for hero in targets:
            if hero.get("hp", 0) <= 0:
                print(f"Skipping dead hero: {hero.get('name', 'Unknown')}, HP: {hero.get('hp', 0)}")
                continue
            stats = calculate_attributes(hero)
            aggro = stats.get("aggro", 100)
            valid_targets.append((hero, aggro))
            total_aggro += aggro

    if not valid_targets:
        print("No valid targets found")
        return None

    if total_aggro == 0:
        return random.choice(valid_targets)[0]

    choice = random.random() * total_aggro
    current_aggro = 0
    for target, aggro in valid_targets:
        current_aggro += aggro
        if choice <= current_aggro:
            return target
    return valid_targets[-1][0]

async def handle_team_victory(interaction, team, hero_team, team_id):
    """Xử lý chiến thắng ải Hỗn Chiến"""
    for pid in team["members"]:
        player = players.get(pid)
        challenge = player.get("challenge_state")
        challenge["win_count"] += 1

    embed = discord.Embed(
        title="Team Hoàn Thành!",
        description=(f"Tổ đội đã đánh bại **{len(hero_team)} hero**!"),
        color=discord.Color.green()
    )
    embed.add_field(name="Ải hiện tại", value=f"{challenge['win_count']} / 5", inline=False)
    msg = ""
    if challenge["win_count"] >= 5:
        reward_gem = 100
        reward_fame = 150
        for pid in team["members"]:
            player = players.get(pid)
            player["gem"] += reward_gem
            player["fame"] = player.get("fame", 0) + reward_fame
            msg = give_item(players,pid, "chaos_fame", 5)
            player["challenge_state"]["active"] = False
            del player["challenge_state"]
        save_players()
        embed = discord.Embed(
            title="🎉 Hoàn Thành Khiêu Chiến Hỗn Chiến!",
            description="Tổ đội đã vượt qua cả 5 ải và chứng minh sức mạnh!",
            color=discord.Color.gold()
        )
        embed.add_field(name="💎 Phần thưởng", value=f"{reward_gem} gem mỗi người", inline=True)
        embed.add_field(name="🏅 Danh vọng", value=f"{reward_fame} điểm mỗi người", inline=True)
        embed.add_field(name="Danh vọng hỗn chiến", value=msg, inline=True)
        await interaction.followup.send(embed=embed, ephemeral=False)
        return

    await interaction.followup.send(embed=embed, view=NextStageView(team["leader"]), ephemeral=False)

async def send_team_turn_view(interaction, team, team_id, hero_team, player):
    if player.get("hp", 0) <= 0:
        challenge = player.get("challenge_state")
        if challenge:
            challenge["active"] = False
        await interaction.followup.send(f"💀 **{player['name']}** đã bị hạ gục!", ephemeral=False)
        return

    embed = discord.Embed(
        title=f"Lượt của {player['name']}",
        description="🧠 Chọn một kỹ năng và mục tiêu để tấn công! (Bạn có 60 giây)",
        color=discord.Color.blue()
    )
    embed.set_footer(text=f"Ải hiện tại: {player['challenge_state']['win_count'] + 1} / 5")
    await interaction.followup.send(embed=embed, view=TeamSkillSelectView(player, hero_team, interaction), ephemeral=True)

def format_buff_label(buff):
    """Format a buff or debuff for display"""
    stat = buff["stat"]
    amount = buff["amount"]
    is_percent = buff.get("is_percent", False)
    duration = buff.get("duration", 1)
    label = EFFECT_LABELS_VI.get(stat, stat)
    return f"{label}{'' if amount < 0 else '+'}{amount}{'%' if is_percent else ''} ({duration} lượt)"

class TeamSkillSelectView(View):
    def __init__(self, player, hero_team, interaction):
        super().__init__(timeout=60)
        self.player = player
        self.hero_team = hero_team
        self.selected_skill = None
        self.interaction = interaction

        skills = player.get("equipped_skills", [None] * 4)
        for i, skill_id in enumerate(skills):
            label = f"Kỹ năng {i+1}"
            disabled = not skill_id
            style = ButtonStyle.primary if not disabled else ButtonStyle.secondary
            button = Button(label=label, style=style, custom_id=f"skill_{i+1}", disabled=disabled)
            button.callback = self.make_skill_callback(i + 1)
            self.add_item(button)

        # Add target selection buttons
        for i, hero in enumerate(self.hero_team):
            if hero["hp"] > 0:
                button = Button(label=f"{hero['name']} (❤️ {hero['hp']:,})", style=ButtonStyle.secondary, custom_id=f"target_{i}")
                button.callback = self.make_target_callback(i)
                self.add_item(button)

        # Add status view button
        status_button = Button(label="📊 Xem trạng thái", style=ButtonStyle.secondary, custom_id="view_status", row=2)
        status_button.callback = self.view_status_callback
        self.add_item(status_button)

    def make_skill_callback(self, slot):
        async def callback(interaction: discord.Interaction):
            self.selected_skill = slot
            self.interaction = interaction
            await interaction.response.defer(ephemeral=True)
        return callback

    def make_target_callback(self, target_idx):
        async def callback(interaction: discord.Interaction):
            if not self.selected_skill:
                await interaction.response.send_message("❗ Vui lòng chọn kỹ năng trước!", ephemeral=True)
                return
            skill_id = self.player.get("equipped_skills", [None] * 4)[self.selected_skill - 1]
            skill_data = skills_data.get(skill_id)
            targets = self.hero_team if skill_data and skill_data.get("aoe", False) else [self.hero_team[target_idx]]
            await handle_turn_based_skill_use(interaction, self.player, self.selected_skill, team_targets=targets)
            self.stop()
        return callback

    async def view_status_callback(self, interaction: discord.Interaction):
        """Display hero team status (HP and active buffs/debuffs)"""
        embed = discord.Embed(
            title="📊 Trạng thái đội Hero",
            description="Danh sách HP và hiệu ứng hiện tại của các hero trong trận đấu.",
            color=discord.Color.green()
        )
        for hero in self.hero_team:
            hp = hero.get("hp", 0)
            status = f"💀 Đã bị hạ gục" if hp <= 0 else f"❤️ {hp:,}"
            buffs = hero.get("active_buffs", [])
            buff_list = [format_buff_label(buff) for buff in buffs] if buffs else ["Không có hiệu ứng"]
            embed.add_field(
                name=f"{hero['name']}",
                value=f"{status}\n**Hiệu ứng**: {', '.join(buff_list)}",
                inline=False
            )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @discord.ui.button(label="❌ Bỏ cuộc", style=ButtonStyle.danger, row=2)
    async def surrender(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("💀 Bạn đã bỏ cuộc khỏi khiêu chiến Hỗn Chiến.", ephemeral=False)
        for pid in teams[self.player["challenge_state"]["team_id"]]["members"]:
            player = players.get(pid)
            player["challenge_state"]["active"] = False
        save_players()
        self.stop()

    async def on_timeout(self):
        if self.player.get("hp", 0) <= 0 or all(h["hp"] <= 0 for h in self.hero_team):
            return
        if self.interaction:
            await self.interaction.followup.send(f"⏰ **{self.player['name']}** đã bỏ qua lượt do không chọn kỹ năng!", ephemeral=True)
        else:
            channel = self.player.get("last_channel")
            if channel:
                await channel.send(f"⏰ **{self.player['name']}** đã bỏ qua lượt do không chọn kỹ năng!")
        team_id = self.player["challenge_state"]["team_id"]
        team = teams.get(team_id)
        await process_team_battle_turns(self.interaction, team, self.hero_team, team_id)

@tree.command(name="wanted", description="Xem bảng truy nã hiện tại")
async def wanted_list_command(interaction: discord.Interaction):
    if not wanted_list:
        await interaction.response.send_message("📭 Hiện không có boss nào bị truy nã.")
        return

    embed = discord.Embed(title="📜 Bảng Truy Nã", color=0xFF0000)
    for w in wanted_list:
        embed.add_field(
            name=f"{w['name']}",
            value=f"💰 Tiền thưởng: {w['gold']} vàng\n💎 Gem: {w['gem']}",
            inline=False
        )
    await interaction.response.send_message(embed=embed)

@tree.command(name="tutorial", description="Hướng dẫn chơi cơ bản cho người mới")
async def tutorial(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)

    embed = discord.Embed(
        title="📜 **PHONG VÂN TRUYỆN: THỜI ĐẠI MỚI 0.9.0 BETA** Hướng Dẫn Cơ Bản",
        description="Dưới đây là những điều bạn cần biết để bắt đầu cuộc hành trình của mình:",
        color=discord.Color.blurple()
    )

    embed.add_field(
        name="🧙♂️ Bắt đầu",
        value=(
             "• Đầu tiên hãy dùng `/register` để tạo nhân vật. Hãy nhớ kĩ mỗi người chỉ có 1 nhân vật duy nhất.\n"
             "• Tiếp theo là chọn nghề (nếu bạn cảm thấy game quá dễ hoặc muốn thử thách bản thân thì bỏ qua bước này cũng được), sử dụng `/class_info` để xem các nghề đang có hiện tại, khi đã chọn được nghề ưng ý thì hãy dùng `/chooseclass` để học. \n"
             "• Dùng lệnh `/profile` để xem thông tin nhân vật bạn vừa tạo. Nhớ vào kiểm tra thường xuyên để xem sức mạnh bản thân đã tiến xa đến đâu nha."
        ),
        inline=False
    )

    embed.add_field(
        name="⚔️ Chiến đấu",
        value=(
            "• Hình như có tiếng Boss đang tới, sử dụng `/boss` để xem thông tin boss hiện tại.\n"
            "• Sử dụng `/skill` để tấn công Boss.\n"
            "• Kết hợp kỹ năng vật lý, phép thuật, và kỹ năng hỗ trợ để tối ưu hoá sát thương."
        ),
        inline=False
    )

    embed.add_field(
        name="📚 Kỹ năng",
        value=(
            "• Dùng `/skills` để xem danh sách kỹ năng có thế học.\n"
            "• Dùng `/learn` để học kỹ năng mới (chú ý số vàng cần để học kỹ năng nhá).\n"
            "• Dùng `/equip_skill` để trang bị kỹ năng đã học vào 4 ô kỹ năng."
        ),
        inline=False
    )

    embed.add_field(
        name="🐾 Đồng hành",
        value=(
            "• Sử dụng `/summon` để triệu hồi đồng hành.\n"
            "• Đồng hành có thể hỗ trợ bạn trong chiến đấu và cũng có thể học kỹ năng riêng."
        ),
        inline=False
    )

    embed.add_field(
        name="💎 Trang bị",
        value=(
            "• Trang bị có thể giúp tăng chỉ số chiến đấu của bạn.\n"
            "• Dùng `/inventory` để xem những món đồ bạn sở hữu và `/equip` để mặc trang bị."
        ),
        inline=False
    )

    embed.add_field(
        name="🌀 Hồi phục",
        value=(
            "• Sau mỗi lượt chiến đấu, bạn tự động hồi 50 stamina (hồi mana nếu có hiệu lực kỹ năng).\n"
            "• Có kỹ năng hỗ trợ riêng cho bản thân và đồng đội. \n"
            "• Khi thoát chiến đấu, dùng `/rest` để nghỉ ngơi và nhanh chóng phục hồi hp, mana và stamina."
        ),
        inline=False
    )

    embed.add_field(
        name="📈 Thuộc tính cơ bản",
        value=(
            "**STR** (Sức mạnh): Tăng thể lực (stamina), công vật lý, HP tối đa (ít).\n"
            "**DEX** (Nhanh nhẹn): Tăng tốc độ, né tránh, tỉ lệ chí mạng (ít), sát thương chí mạng và công vật lý.\n"
            "**INT** (Trí tuệ): Tăng mana, công phép, khiên phép, thủ phép (ít) chính xác cho pháp sư.\n"
            "**VIT** (Thể chất): Tăng HP tối đa, thủ vật lý, phản đòn, kháng hiệu ứng.\n"
            "**LCK** (May mắn): Tăng tỷ lệ chí mạng (cao), phần thưởng vàng, kinh nghiệm và tỉ lệ rơi đồ.\n"
            "**SEN** (Cảm nhận): Tăng mana, kháng phản đòn, thủ phép, khiên phép, công phép (ít), né tránh và một phần HP/mana tối đa."
        ),
        inline=False
    )

    embed.set_footer(text="Chúc bạn may mắn trên hành trình chinh phục các Boss!")

    await interaction.followup.send(embed=embed, ephemeral=True)

@tree.command(name="setbosschannel", description="Chọn kênh để thông báo boss xuất hiện")
@app_commands.describe(channel="Chọn kênh bạn muốn dùng để thông báo boss")
async def set_boss_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❗ Bạn cần quyền **Admin** để dùng lệnh này.", ephemeral=True)
        return

    gid = str(interaction.guild.id)
    guild_configs[gid] = {
    "boss_channel_id": channel.id,  # Kênh boss thường
    "ultimate_boss_channel_id": channel.id  # Kênh Ultimate Boss (mặc định ban đầu có thể giống nhau)
}
    save_config()
    await interaction.response.send_message(f"✅ Đã đặt kênh thông báo boss là {channel.mention}")

@tree.command(name="setbosschannelthread", description="Chọn thread để thông báo boss xuất hiện")
@app_commands.describe(thread="Chọn thread bạn muốn dùng để thông báo boss")
async def set_boss_thread(interaction: discord.Interaction, thread: discord.Thread):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❗ Bạn cần quyền **Admin** để dùng lệnh này.", ephemeral=True)
        return

    gid = str(interaction.guild.id)
    if gid not in guild_configs:
        guild_configs[gid] = {}

    guild_configs[gid]["boss_thread_id"] = thread.id
    save_config()

    await interaction.response.send_message(f"✅ Đã đặt thread thông báo boss là {thread.mention}")

@tree.command(name="setultimatebosschannel", description="Chọn kênh để thông báo Ultimate Boss")
@app_commands.describe(channel="Chọn kênh bạn muốn dùng để thông báo Ultimate Boss")
async def set_ultimate_boss_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❗ Bạn cần quyền **Admin** để dùng lệnh này.", ephemeral=True)
        return

    gid = str(interaction.guild.id)
    if gid not in guild_configs:
        guild_configs[gid] = {}

    guild_configs[gid]["ultimate_boss_channel_id"] = channel.id
    save_config()
    await interaction.response.send_message(f"✅ Đã đặt kênh thông báo Ultimate Boss là {channel.mention}")

@tree.command(name="setultimatebossthread", description="Chọn thread để thông báo Ultimate Boss")
@app_commands.describe(thread="Chọn thread bạn muốn dùng để thông báo Ultimate Boss")
async def set_ultimate_boss_thread(interaction: discord.Interaction, thread: discord.Thread):
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message("❗ Bạn cần quyền **Admin** để dùng lệnh này.", ephemeral=True)
        return

    gid = str(interaction.guild.id)
    if gid not in guild_configs:
        guild_configs[gid] = {}

    guild_configs[gid]["ultimate_boss_thread_id"] = thread.id
    save_config()
    await interaction.response.send_message(f"✅ Đã đặt **Ultimate Boss thread** là {thread.mention}")

class LibraryView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(self.CompanionDexButton())

    class CompanionDexButton(ui.Button):
        def __init__(self):
            super().__init__(label="📚 Đồ Giám Đồng Hành", style=discord.ButtonStyle.primary)

        async def callback(self, interaction: Interaction):
            await interaction.response.defer(ephemeral=True)

            with open("companion_uniqueskills.json", encoding="utf-8") as f:
                unique_skills = json.load(f)

            pages = []
            for i in range(0, len(companion_catalog), 2):
                embed = discord.Embed(title="📚 Đồ Giám Đồng Hành", color=discord.Color.teal())
                companions = companion_catalog[i:i + 2]

                for j, comp in enumerate(companions, start=i + 1):
                    comp["rarity"] = "legendary"
                    comp["talent"] = 10
                    comp["level"] = 300
                    stats = calculate_companion_attributes(comp)

                    desc = (
                        f"🎖️ Talent: **{comp['talent']}** | Cấp: **{comp['level']}**\n"
                        f"STR: `{stats['str']}` | DEX: `{stats['dex']}` | INT: `{stats['int']}` | "
                        f"VIT: `{stats['vit']}` | SEN: `{stats['sen']}`\n"
                    )

                    skill_id = comp.get("unique_skill_id")
                    skill = unique_skills.get(skill_id)

                    if skill:
                        name_line = f"🎯 **{skill['name']}** (`{skill_id}`)"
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
                                buffs.append(f"➖ {EFFECT_LABELS_VI.get(effect['stat'], '???')} {amount} ({effect['duration']} lượt)")
                        skill_text = f"{skill.get('desc', 'Không có mô tả.')}\n" + "\n".join(cost + [scale] + buffs)
                    else:
                        name_line = "❌ Không tìm thấy kỹ năng"
                        skill_text = f"`{skill_id}`"

                    embed.add_field(
                        name=f"{j}. {comp['name']} ({comp['rarity'].capitalize()} - {comp['class']})",
                        value=desc + f"\n{name_line}\n{skill_text}",
                        inline=False
                    )

                pages.append(embed)

            view = CompanionDexPaginator(pages)
            await interaction.followup.send(embed=pages[0], view=view, ephemeral=True)

class CompanionDexPaginator(ui.View):
    def __init__(self, embeds):
        super().__init__(timeout=120)
        self.embeds = embeds
        self.page = 0
        self.total_pages = len(embeds)

    @ui.button(label="◀️ Trước", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction: Interaction, button: ui.Button):
        self.page = (self.page - 1) % self.total_pages
        await interaction.response.edit_message(embed=self.embeds[self.page], view=self)

    @ui.button(label="▶️ Sau", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: Interaction, button: ui.Button):
        self.page = (self.page + 1) % self.total_pages
        await interaction.response.edit_message(embed=self.embeds[self.page], view=self)

@tree.command(name="library", description="Xem thông tin thư viện trong game")
async def library(interaction: Interaction):
    embed = Embed(
        title="🏛️ Thư Viện",
        description="Khám phá các kiến thức trong thế giới game:\n\n"
                    "- 📖 Hướng dẫn kỹ năng\n"
                    "- 🧬 Chỉ số nhân vật\n"
                    "- ⚔️ Hệ thống trang bị\n"
                    "- 🐾 Đồ giám đồng hành\n\n"
                    "Nhấn nút bên dưới để xem chi tiết!",
        color=0x9b59b6
    )
    await interaction.response.send_message(embed=embed, view=LibraryView(), ephemeral=True)

@tasks.loop(minutes=20)
async def refresh_wanted_list():
    generate_wanted_list()
    print("🔄 Đã làm mới bảng truy nã.")
    
def generate_wanted_list():
    global wanted_list
    combined_list = boss_list + ultimate_boss_list
    selected_bosses = random.sample(combined_list, 9)

    wanted_list = []
    for boss in selected_bosses:
        wanted_list.append({
            "id": boss["id"],
            "name": boss["name"],
            "gold": random.randint(10000, 50000),
            "gem": random.randint(1, 10),
            "timestamp": int(time.time())
        })

@tree.command(name="advancedpassive", description="Xem hoặc nâng cấp kỹ năng bị động nâng cao")
@app_commands.describe(skill_id="ID kỹ năng bị động nâng cao (bỏ trống để xem danh sách)")
async def advancedpassive(interaction: discord.Interaction, skill_id: Optional[str] = None):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    player_class = p.get("class")
    level = p.get("level", 1)
    learned = p.get("passive_skills", {})

    if level < 60:
        await interaction.response.send_message("🔒 Bạn cần đạt cấp **60 trở lên** để học kỹ năng bị động nâng cao.", ephemeral=True)
        return

    if not skill_id:
        msg = f"📘 **Kỹ năng bị động nâng cao cho class `{player_class}`:**\n"
        found = False
        for key, skill in advance_passives.items():
            if skill.get("class") != player_class:
                continue
            found = True
            lv = learned.get(key, 0)
            max_level = skill.get("max_level", 10)
            msg += f"🔸 **{skill['name']}** (`{key}`) (Lv {lv}/{max_level})\n"
        if not found:
            msg += "⚠️ Không có kỹ năng nâng cao nào cho class này."
        await interaction.response.send_message(msg, ephemeral=True)
        return

    skill = advance_passives.get(skill_id)
    if not skill or skill.get("class") != player_class:
        await interaction.response.send_message("❌ Không tìm thấy kỹ năng nâng cao này cho class của bạn.", ephemeral=True)
        return

    skill_level = learned.get(skill_id, 0)
    effects = skill.get("effects_per_level", {})
    effect_msg = ""

    for k, v in effects.items():
        label = EFFECT_LABELS_VI.get(k, k.upper())
        value = calculate_scaled_effect(v, skill_level)
        if "percent" in k or "bonus" in k or k == "effect_res":
            effect_msg += f"• {label}: +{round(value, 2)}%\n"
        elif k == "crit_dmg":
            effect_msg += f"• {label}: x{round(value, 2)}\n"
        else:
            effect_msg += f"• {label}: +{int(value)}\n"

    msg = (
        f"📘 Kỹ năng nâng cao **{skill['name']}** - cấp {skill_level}/{skill['max_level']}\n"
        f"📖 {skill['desc']}\n"
        f"🧪 Hiệu ứng hiện tại:\n{effect_msg or 'Chưa có'}"
    )
    view = AdvancedUpgradeView(skill_id, uid)
    await interaction.response.send_message(msg, view=view, ephemeral=True)

class AdvancedUpgradeView(discord.ui.View):
    def __init__(self, skill_id, uid):
        super().__init__(timeout=60)
        self.skill_id = skill_id
        self.uid = uid

    @discord.ui.button(label="⬆️ Nâng cấp", style=discord.ButtonStyle.green)
    async def upgrade_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        p = players.get(self.uid)
        skill = advance_passives.get(self.skill_id)
        if not p or not skill:
            await interaction.response.send_message("❌ Có lỗi xảy ra.", ephemeral=True)
            return

        learned = p.setdefault("passive_skills", {})
        level = learned.get(self.skill_id, 0)
        max_level = skill["max_level"]

        if level >= max_level:
            await interaction.response.send_message(f"🔺 {skill['name']} đã đạt cấp tối đa.", ephemeral=True)
            return

        next_level = level + 1
        gold_cost = 10000 * next_level

        if p.get("gold", 0) < gold_cost:
            await interaction.response.send_message(f"💰 Không đủ vàng (cần {gold_cost} vàng).", ephemeral=True)
            return

        p["gold"] -= gold_cost
        learned[self.skill_id] = next_level
        save_players()

        # Hiệu ứng mới
        effects = skill.get("effects_per_level", {})
        effect_msg = ", ".join(
            f"{EFFECT_LABELS_VI.get(k, k)}: +{round(calculate_scaled_effect(v, next_level), 2)}"
            for k, v in effects.items()
        )

        await interaction.response.edit_message(
            content=(
                f"✅ Đã nâng cấp **{skill['name']}** lên cấp {next_level} "
                f"(tốn 💰 {gold_cost} vàng).\n"
                f"📖 {skill['desc']}\n"
                f"🧪 Hiệu ứng hiện tại: {effect_msg}"
            ),
            view=AdvancedUpgradeView(self.skill_id, self.uid)
        )

@tree.command(name="event", description="Xem các sự kiện đang diễn ra")
async def event(interaction: discord.Interaction):
    embed = discord.Embed(title="📅 Sự kiện đang diễn ra", color=0x00ffcc)
    embed.description = (
        "• 🎁 Thưởng cấp độ\n"
        "• 🪙 Sự kiện **Thu thập Xu Cổ**: Tiêu diệt boss sẽ có tỉ lệ nhận được **Thông Bảo**, dùng để đổi phần thưởng trong Shop Xu Cổ.\n"
        "• ☠️ Sự kiện **Khiêu Chiến Tử Thần**: Chống lại một kẻ địch đáng sợ từ bóng tối để giành phần thưởng hiếm."
    )
    view = EventMainView()
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class EventMainView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)

    @discord.ui.button(label="🎁 Thưởng cấp độ", style=discord.ButtonStyle.primary)
    async def view_rewards(self, interaction: discord.Interaction, button: discord.ui.Button):
        await send_level_reward_embed(interaction)

    @discord.ui.button(label="🛒 Shop Xu Cổ", style=discord.ButtonStyle.secondary)
    async def view_tongbao_shop(self, interaction: discord.Interaction, button: discord.ui.Button):
        await send_tongbao_shop_embed(interaction)

    @discord.ui.button(label="☠️ Khiêu Chiến Tử Thần", style=discord.ButtonStyle.danger)
    async def view_death_event_info(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(
            title="☠️ Khiêu Chiến Tử Thần",
            description=(
                "Một kẻ địch từ bóng tối đã trỗi dậy... Bạn có dám đối mặt với hắn không?\n\n"
                "**Phần thưởng**: Trang bị hiếm\n"
                "**Khuyến cáo**: Đây là thử thách khó, hãy chuẩn bị kỹ lưỡng! (Cần 5 ấn tử thần để khiêu chiến)\n"
            ),
            color=0x8B0000
        )
        view = DeathChallengeStartView()
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class DeathChallengeStartView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=60)

    @discord.ui.button(label="🔥 Bắt đầu khiêu chiến", style=discord.ButtonStyle.primary)
    async def start_challenge(self, interaction: discord.Interaction, button: discord.ui.Button):
        await handle_death_challenge(interaction)

async def handle_death_challenge(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    
    # Kiểm tra có trong tổ đội
    team_id = p.get("team_id")
    if not team_id or team_id not in teams or uid not in teams[team_id]["members"]:
        await interaction.response.send_message("❗ Bạn cần phải tham gia một tổ đội trước.", ephemeral=True)
        return

    # Kiểm tra có đủ 5 ấn tử thần trong túi
    inv = p.get("inventory", [])
    seal_id = "death_seal"
    total_seals = sum(item["amount"] for item in inv if item.get("item_id") == seal_id)
    if total_seals < 5:
        await interaction.response.send_message("❗ Bạn cần có **5 Ấn Tử Thần** để triệu hồi boss này.", ephemeral=True)
        return

    # Load dữ liệu boss Tử Thần
    try:
        with open("ultra_godlike.json", "r", encoding="utf-8") as f:
            boss_list = json.load(f)
    except:
        await interaction.response.send_message("❌ Lỗi khi tải dữ liệu boss.", ephemeral=True)
        return

    boss_raw = next((b for b in boss_list if b.get("id") == "godlike02"), None)
    if not boss_raw:
        await interaction.response.send_message("❌ Không tìm thấy dữ liệu boss Tử Thần.", ephemeral=True)
        return

    boss_stats = calculate_boss_attributes_full(boss_raw)

    # Kiểm tra boss đang tồn tại
    team_boss_key = f"team_{team_id}_boss"
    if team_boss_key in battles:
        await interaction.response.send_message("⚠️ Tổ đội của bạn đã có boss đang tồn tại.", ephemeral=True)
        return

    # Tạo boss object
    boss_obj = {
        "id": boss_raw["id"],
        "name": boss_raw["name"],
        "max_hp": boss_stats["max_hp"],
        "current_hp": boss_stats["max_hp"],
        "xp": boss_raw["xp"],
        "gold": boss_raw["gold"],
        "atk_type": boss_raw.get("atk_type", "physical"),
        "str": boss_raw.get("str", 0),
        "dex": boss_raw.get("dex", 0),
        "int": boss_raw.get("int", 0),
        "vit": boss_raw.get("vit", 0),
        "hit_by": {},
        "hp_by": {mem: boss_stats["max_hp"] for mem in teams[team_id]["members"]},
        "drops": boss_raw.get("drops", []),
        "buffs": boss_raw.get("buffs", []),
        "debuffs": boss_raw.get("debuffs", []),
        "team_id": team_id,
        "type": "godlike",
        "participants": list(teams[team_id]["members"]),
        "log": [],
        "turn": None
    }

    battles[team_boss_key] = {
        "boss": boss_obj,
        "stats": boss_stats
    }

    # Trừ 5 ấn tử thần khỏi túi
    seals_needed = 5
    for item in inv:
        if item.get("item_id") == seal_id and seals_needed > 0:
            if item["amount"] > seals_needed:
                item["amount"] -= seals_needed
                seals_needed = 0
                break
            else:
                seals_needed -= item["amount"]
                item["amount"] = 0
    # Xoá item có amount = 0
    p["inventory"] = [item for item in inv if item.get("amount", 1) > 0]
    save_players()

    leader_id = teams[team_id].get("leader")
    leader_name = players.get(leader_id, {}).get("name", "Không rõ")
    
    embed = discord.Embed(
        title=f"💀 Tổ đội của **{leader_name}** đã triệu hồi Boss: {boss_obj['name']}",
        description=(
            f"**Loại tấn công:** {boss_obj['atk_type'].capitalize()}\n"
            f"Dùng lệnh `/skill` để bắt đầu chiến đấu!"
        ),
        color=discord.Color.dark_red()
    )
    embed.set_footer(text="Chỉ các thành viên trong đội có thể tham chiến.")

    await interaction.response.send_message(embed=embed)

async def send_level_reward_embed(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa tạo nhân vật.", ephemeral=True)
        return

    with open("levelrewards.json", encoding="utf-8") as f:
        rewards_data = json.load(f)["levels"]

    claimed = player.setdefault("claimed_levels", [])
    embed = discord.Embed(title="🎁 Mốc thưởng cấp độ", color=0x00ffff)
    embed.set_footer(text="Chỉ có thể nhận 1 lần nếu đủ cấp độ.")

    levels = sorted(int(k) for k in rewards_data.keys())
    for lvl in levels:
        reward_list = rewards_data[str(lvl)]
        items = ""
        for item in reward_list:
            item_id = item["item_id"]
            amount = item["amount"]

            if item_id == "gold":
                name = "vàng"
            elif item_id == "gem":
                name = "đá quý"
            else:
                name = ITEMS_DATA.get(item_id, {}).get("name", item_id)

            items += f"- {amount}x {name}\n"

        status = "✅ Đã nhận" if lvl in claimed else ("🟢 Có thể nhận" if player["level"] >= lvl else "🔒 Chưa đủ cấp")
        embed.add_field(name=f"Cấp {lvl} ({status})", value=items, inline=False)

    view = LevelClaimView(levels)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

async def send_tongbao_shop_embed(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa tạo nhân vật.", ephemeral=True)
        return

    try:
        with open("tongbaoshop.json", encoding="utf-8") as f:
            shop_data = json.load(f)
    except Exception as e:
        await interaction.response.send_message(f"⚠️ Lỗi tải shop: {e}", ephemeral=True)
        return

    embed = discord.Embed(
        title="🎊 Sự Kiện: Xu Bảo Rơi Rụng 🎊",
        description=(
            "🪙 Trong thời gian diễn ra sự kiện, khi hoàn thành đánh boss bạn sẽ có cơ hội nhận được **Xu Bảo** – "
            "một loại tiền cổ quý hiếm có thể đổi nhiều vật phẩm hấp dẫn.\n\n"
            "💰 Dưới đây là các vật phẩm bạn có thể đổi bằng **Thông Bảo**:"
        ),
        color=discord.Color.gold()
    )
    embed.set_footer(text="Dùng Thông Bảo để mua các vật phẩm sự kiện.")

    for item_id, item in shop_data.items():
        name = item.get("name", item_id)
        desc = item.get("desc", "")
        price = item.get("price", 0)

        # Nếu là trang bị thì lấy tên/desc từ equipment_library
        if item.get("type") == "equip":
            equip_data = EQUIPMENT_LIBRARY.get(item_id, {})
            name = equip_data.get("name", name)
            desc = equip_data.get("description", desc)

        embed.add_field(
            name=f"{name} - 🪙 {price} Thông Bảo",
            value=desc or "*Không có mô tả.*",
            inline=False
        )

    view = TongBaoShopView(shop_data)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class TongBaoShopView(discord.ui.View):
    def __init__(self, shop_data):
        super().__init__(timeout=60)
        for item_id, item in shop_data.items():
            self.add_item(TongBaoBuyButton(item_id=item_id, item=item))

def get_inventory_item(inventory, item_id):
    for item in inventory:
        if item.get("item_id") == item_id:
            return item
    return None

class TongBaoBuyButton(discord.ui.Button):
    def __init__(self, item_id, item):
        self.item_id = item_id
        self.item = item

        # Lấy tên item từ item hoặc library
        name = item.get("name") or EQUIPMENT_LIBRARY.get(item_id, {}).get("name", item_id)
        label = f"Mua {name}"
        super().__init__(label=label, style=discord.ButtonStyle.success)

    async def callback(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        player = players.get(uid)
        if not player:
            await interaction.response.send_message("❗ Bạn chưa tạo nhân vật.", ephemeral=True)
            return

        inventory = player.setdefault("inventory", [])
        price = self.item.get("price", 0)
        amount = self.item.get("amount", 1)

        tongbao_item = get_inventory_item(inventory, "tongbao")
        current_coin = tongbao_item.get("amount", 0) if tongbao_item else 0

        if current_coin < price:
            await interaction.response.send_message(
                f"❌ Bạn không đủ Thông Bảo (cần {price}, có {current_coin}).", ephemeral=True
            )
            return

        # Trừ xu
        tongbao_item["amount"] -= price

        # Phân loại item: equip thì dùng give_equipment
        item_type = self.item.get("type")

        if item_type == "equip":
            # Tạo trang bị từ thư viện
            equip_base = EQUIPMENT_LIBRARY.get(self.item_id)
            if not equip_base:
                await interaction.response.send_message("❗ Trang bị không tồn tại trong thư viện.", ephemeral=True)
                return

            # Tạo dữ liệu trang bị cụ thể
            equipment_data = {
                "item_id": self.item_id,
                "rarity": self.item.get("rarity", "common"),
                "power": self.item.get("power", 1),
                "type": "equip",
                "identified": False,
                "unlocked": True,
                "identify_count": 1,
                "bonus": self.item.get("bonus", {})
            }
            give_equipment(players, uid, equipment_data)
        else:
            give_item(players, uid, self.item_id, amount)

        save_players()

        item_name = self.item.get("name") or EQUIPMENT_LIBRARY.get(self.item_id, {}).get("name", self.item_id)
        await interaction.response.send_message(
            f"✅ Bạn đã mua **{amount}x {item_name}** bằng {price} Thông Bảo!", ephemeral=True
        )

class LevelClaimView(discord.ui.View):
    def __init__(self, levels):
        super().__init__(timeout=60)
        for lvl in levels:
            self.add_item(LevelClaimButton(level=lvl))

class LevelClaimButton(discord.ui.Button):
    def __init__(self, level):
        super().__init__(label=f"Nhận cấp {level}", style=discord.ButtonStyle.success, custom_id=f"claim_level_{level}")
        self.level = level

    async def callback(self, interaction: discord.Interaction):
        uid = str(interaction.user.id)
        player = players.get(uid)
        if not player:
            await interaction.response.send_message("❗ Bạn chưa tạo nhân vật.", ephemeral=True)
            return

        with open("levelrewards.json", encoding="utf-8") as f:
            rewards_data = json.load(f)["levels"]

        claimed = player.setdefault("claimed_levels", [])
        if self.level in claimed:
            await interaction.response.send_message(f"⚠️ Bạn đã nhận mốc cấp {self.level} rồi!", ephemeral=True)
            return

        if player.get("level", 0) < self.level:
            await interaction.response.send_message(f"🔒 Bạn chưa đủ cấp ({self.level}) để nhận!", ephemeral=True)
            return

        claimed.append(self.level)
        reward_items = rewards_data[str(self.level)]
        for item in reward_items:
            give_item(players, uid, item["item_id"], item["amount"])

        save_players()
        await interaction.response.send_message(
            f"🎉 Bạn đã nhận mốc cấp {self.level}!\n" +
            "\n".join([f"- {r['amount']}x `{r['item_id']}`" for r in reward_items]),
            ephemeral=True
        )


@tasks.loop(minutes=5)
async def auto_save():
    save_players()
    print("💾 Đã lưu dữ liệu người chơi.")

@tasks.loop(minutes=2)
async def spawn_boss():
    global boss_active

    # Nếu boss còn sống quá lâu, xóa boss
    if boss_active and boss_active["current_hp"] > 0:
        for guild in bot.guilds:
            gid = str(guild.id)
            config = guild_configs.get(gid)
            if config:
                # Ưu tiên thông báo vào thread nếu có
                thread_id = config.get("boss_thread_id")
                channel_id = config.get("boss_channel_id")
                target_channel = None

                if thread_id:
                    try:
                        target_channel = await bot.fetch_channel(thread_id)
                    except:
                        pass
                if not target_channel and channel_id:
                    target_channel = bot.get_channel(channel_id)

                if target_channel:
                    try:
                        if "message" in boss_active:
                            await boss_active["message"].delete()
                    except:
                        pass

                    if boss_active:
                        boss_name = boss_active.get("name", "Không rõ")
                    else:
                        boss_name = "Boss"

                    embed = discord.Embed(
                        title="💨 Boss đã bỏ trốn!",
                        description=f"**{boss_name}** đã rút lui vì không bị tiêu diệt sau 2 phút...",
                        color=discord.Color.dark_gray()
                    )

                    await target_channel.send(embed=embed)
        boss_active = None
    # Tạo boss mới (đoạn code tạo boss bạn đã có sẵn)
    boss = random.choice(boss_list)
    stats = calculate_boss_attributes_full(boss)

    boss_active = {
        "id": boss["id"],
        "name": boss["name"],
        "max_hp": stats["max_hp"],
        "current_hp": stats["max_hp"],
        "xp": boss["xp"],
        "gold": boss["gold"],
        "atk_type": boss.get("atk_type", "physical"),
        "str": boss.get("str", 0),
        "dex": boss.get("dex", 0),
        "int": boss.get("int", 0),
        "vit": boss.get("vit", 0),
        "hit_by": {},
        "hp_by": {},
        "drops": boss.get("drops", []),
        "buffs": boss.get("buffs", []),
        "debuffs": boss.get("debuffs", []),
        "message": None
    }
    # Gửi embed thông báo boss xuất hiện
    for guild in bot.guilds:
        gid = str(guild.id)
        if gid in guild_configs:
            config = guild_configs[gid]
            thread_id = config.get("boss_thread_id")
            channel_id = config.get("boss_channel_id")
            target_channel = None

            if thread_id:
                try:
                    target_channel = await bot.fetch_channel(thread_id)
                except:
                    pass
            if not target_channel and channel_id:
                target_channel = bot.get_channel(channel_id)

            if target_channel:
                embed = discord.Embed(
                    title=f"⚠️ Boss xuất hiện: {boss['name']}",
                    description=(
                        f"**HP:** {stats['max_hp']:,}\n"
                        f"**Loại tấn công:** {boss_active['atk_type'].capitalize()}\n\n"
                        f"Dùng lệnh `/skill` để chiến đấu!"
                    ),
                    color=discord.Color.red()
                )
                embed.set_footer(text="⏳ Boss sẽ chạy trốn sau 2 phút nếu không bị tiêu diệt.")
                msg = await target_channel.send(embed=embed)

                # Lưu lại message để có thể xóa nếu hết thời gian
                if isinstance(boss_active, dict):
                    boss_active["message"] = msg

                async def delete_boss_msg_later():
                    await asyncio.sleep(119)
                    try:
                        await msg.delete()
                    except:
                        pass

                bot.loop.create_task(delete_boss_msg_later())


@tasks.loop(minutes=10)
async def spawn_ultimate_boss():
    global ultimate_boss_active

    if ultimate_boss_active and ultimate_boss_active["current_hp"] > 0:
        for guild in bot.guilds:
            gid = str(guild.id)
            if gid in guild_configs:
                thread_id = guild_configs[gid].get("ultimate_boss_thread_id")
                channel_id = guild_configs[gid].get("ultimate_boss_channel_id") or guild_configs[gid].get("boss_channel_id")
                target_channel = None

                if thread_id:
                    try:
                        target_channel = await bot.fetch_channel(thread_id)
                    except:
                        pass
                if not target_channel and channel_id:
                    target_channel = bot.get_channel(channel_id)

                if target_channel:
                    try:
                        if "message" in ultimate_boss_active:
                            await ultimate_boss_active["message"].delete()
                    except:
                        pass
                    if ultimate_boss_active:
                        boss_name = ultimate_boss_active.get("name", "Không rõ")
                    else:
                        boss_name = "Boss"

                    embed = discord.Embed(
                        title="💨 Ultimate Boss biến mất!",
                        description=f"**{boss_name}** đã biến mất sau 10 phút!",
                        color=discord.Color.dark_gray()
                    )
                    await target_channel.send(embed=embed)
        ultimate_boss_active = None

    boss = random.choice(ultimate_boss_list)
    stats = calculate_boss_attributes_full(boss)

    ultimate_boss_active = {
        "id": boss["id"],
        "name": boss["name"],
        "max_hp": stats["max_hp"],
        "current_hp": stats["max_hp"],
        "xp": boss["xp"],
        "gold": boss["gold"],
        "atk_type": boss.get("atk_type", "physical"),
        "str": boss.get("str", 0),
        "dex": boss.get("dex", 0),
        "int": boss.get("int", 0),
        "vit": boss.get("vit", 0),
        "hit_by": {},
        "hp_by": {},
        "drops": boss.get("drops", []),
        "buffs": boss.get("buffs", []),
        "debuffs": boss.get("debuffs", []),
        "message": None
    }

    for guild in bot.guilds:
        gid = str(guild.id)
        if gid in guild_configs:
            config = guild_configs[gid]
            thread_id = config.get("ultimate_boss_thread_id")
            channel_id = config.get("ultimate_boss_channel_id") or config.get("boss_channel_id")

            target_channel = None
            if thread_id:
                try:
                    target_channel = await bot.fetch_channel(thread_id)
                except:
                    pass
            if not target_channel and channel_id:
                target_channel = bot.get_channel(channel_id)

            if target_channel:
                embed = discord.Embed(
                    title=f"🔥 ULTIMATE BOSS: {boss['name']}",
                    description=(
                        f"**HP:** {stats['max_hp']:,}\n"
                        f"**Loại tấn công:** {ultimate_boss_active['atk_type'].capitalize()}\n\n"
                        f"Dùng lệnh `/skill` để chiến đấu!"
                    ),
                    color=discord.Color.purple()
                )
                embed.set_footer(text="⏳ Ultimate Boss sẽ rút lui sau 10 phút.")
                msg = await target_channel.send(embed=embed)
                ultimate_boss_active["message"] = msg

                async def delete_msg_later():
                    await asyncio.sleep(599)
                    try:
                        await msg.delete()
                    except:
                        pass

                bot.loop.create_task(delete_msg_later())




@bot.event
async def on_ready():
    await tree.sync()
    load_players()
    refresh_wanted_list.start()
    auto_save.start()
    spawn_boss.start()
    spawn_ultimate_boss.start()
    print(f"✅ Bot đã đăng nhập dưới tên {bot.user}")

token = os.getenv("DISCORD_BOT_TOKEN")
if token:
    bot.run(token)
