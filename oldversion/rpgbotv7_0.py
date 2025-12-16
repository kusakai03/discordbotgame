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
from rpgbotcompanion import CLASS_LABELS, calculate_companion_full_stats, companion_attack, companion_attack_pvp, create_companion_embed, create_offensive_skill_embed, create_passive_skill_embed, generate_random_companion, get_battle_companion, get_companion_by_index, give_companion_exp, is_offensive_skill, load_comp_passive_skills, load_companion_skills
from rpgbotequipment import EFFECT_LABELS_VI, RARITY_COLORS_RGB, RARITY_COLORS, WEAPON_TYPE_LABELS_VI, calculate_attributes, calculate_scaled_effect, get_main_attributes_text,give_item,dismantle_equipment,calculate_boss_attributes_full, apply_equipment_stats,generate_equipment_from_catalog, identify_equipment, format_equipment, get_random_loot_for_boss
from discord import ButtonStyle

intents = discord.Intents.default()
intents.message_content = True
bot = discord.Client(intents=intents)
tree = app_commands.CommandTree(bot)

players = {}
battles = {}
wanted_list = []

boss_active = None
ultimate_boss_active = None 

def load_fame_shop():
    with open("fameshop.json", "r", encoding="utf-8") as f:
        return json.load(f)


# Load skills from JSON
SKILL_FILE = "skills.json"
if os.path.exists(SKILL_FILE):
    with open(SKILL_FILE, "r", encoding="utf-8") as f:
        skills_data = json.load(f)
else:
    skills_data = {}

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
    if boss:
        boss_alive = boss.get("current_hp", 0) > 0
        is_battle_tower = boss.get("battle_tower", False)

        if not is_battle_tower:  # ✅ Chỉ kiểm tra boss đổi nếu KHÔNG phải battle tower
            if boss_type == "ultimate" and ultimate_boss_active != boss:
                await interaction.response.send_message("⚠️ Boss đã thay đổi. Hãy dùng lệnh lại để cập nhật.", ephemeral=True)
                return
            elif boss_type != "ultimate" and boss_active != boss:
                await interaction.response.send_message("⚠️ Boss đã thay đổi. Hãy dùng lệnh lại để cập nhật.", ephemeral=True)
                return

        if not boss_alive:
            await interaction.response.send_message("⚰️ Boss đã bị tiêu diệt. Không thể tiếp tục tấn công!", ephemeral=True)
            return

    uid = str(interaction.user.id)
    show = "battle_tower" in boss if boss else False
    if player.get("hp", 0) <= 0:
        await interaction.response.send_message("💀 Bạn đã bị hạ gục và không thể hành động.", ephemeral=True)
        return
    if not (1 <= slot <= 4):
        await interaction.response.send_message("❗ Vị trí kỹ năng phải từ 1 đến 4.", ephemeral=show)
        return

    skill_key = player.get("equipped_skills", [None]*4)[slot - 1]
    if not skill_key:
        await interaction.response.send_message("❗ Chưa trang bị kỹ năng ở vị trí này.", ephemeral=show)
        return

    skill = skills_data.get(skill_key)
    if not skill:
        await interaction.response.send_message("❗ Kỹ năng không tồn tại.", ephemeral=show)
        return

    base_stats = calculate_attributes(player)
    stats = base_stats
    msg = ""

    # Kiểm tra vũ khí
    equipped_weapon = player.get("equipped_items", {}).get("weapon", {})
    weapon_id = equipped_weapon.get("item_id")
    weapon_data = EQUIPMENT_LIBRARY.get(weapon_id, {})
    current_weapon_type = weapon_data.get("weapon_type", None)
    if skill.get("weapon_type", "any") != "any" and skill["weapon_type"] != current_weapon_type:
        await interaction.response.send_message(
            f"❗ Kỹ năng **{skill['name']}** yêu cầu vũ khí loại **{skill['weapon_type']}**, "
            f"nhưng bạn đang dùng **{current_weapon_type or 'không rõ'}**.",
            ephemeral=show
        )
        return
    if skill["weapon_type"] == "revolver":
        ammo = player.get("c_ammo", 0)
        if ammo < 1:
            await interaction.response.send_message("❗ Không còn đạn để sử dụng kỹ năng súng.", ephemeral=show)
            return
        # Trừ 1 đạn
        player["c_ammo"] = ammo - 1

    # ===== Hỗ trợ (buff/heal)
    if skill["type"] == "support":
        if skill.get("has_target") and target_user:
            target_player = players.get(str(target_user.id))
            if not target_player:
                await interaction.response.send_message("❗ Người chơi được chọn không tồn tại.", ephemeral=show)
                return
        else:
            target_player = player

        target_stats = calculate_attributes(target_player)

        if player["mana"] < skill["mana_cost"]:
            await interaction.response.send_message("❗ Không đủ mana.", ephemeral=show)
            return
        player["mana"] -= skill["mana_cost"]

        target_player.setdefault("active_buffs", [])
        for buff in skill.get("support", []):
            stat = buff["stat"]
            amt = buff["amount"]
            is_percent = buff.get("is_percent", False)
            duration = buff.get("duration", 1)

            # 💀 Hồi sinh nếu target chết và dùng kỹ năng revive
            if stat == "revive":
                if target_player.get("hp", 0) > 0:
                    msg += f"\n⚠️ {target_player['name']} đang sống, không thể hồi sinh!"
                else:
                    revived = 1000
                    target_player["hp"] = revived
                    boss["hp_by"][str(target_user.id)] = revived
                    msg += f"\n✨ {target_player['name']} được hồi sinh với {revived} HP!"
                companion_info = target_player.get("battle_companion")
                if companion_info:
                    companion = companion_info.get("data")
                    comp_stats = calculate_companion_full_stats(companion)
                    if companion and companion.get("hp", 0) <= 0:
                        revived_comp_hp = 1000  # hoặc tùy chỉnh
                        companion["hp"] = revived_comp_hp
                        msg += f"\n🐾 Companion **{companion.get('name', '???')}** của {target_player['name']} được hồi sinh với {revived_comp_hp} HP!"
                continue  
            # ❌ Nếu đã chết thì bỏ qua các hiệu ứng còn lại
            if target_player.get("hp", 0) <= 0:
                msg += f"\n💀 {target_player['name']} đã gục. Không thể nhận hiệu ứng **{stat}**."
                continue


            if stat == "hp":
                healed = int(target_stats["max_hp"] * amt / 100) if is_percent else amt
                target_player["hp"] = min(target_stats["max_hp"], target_player.get("hp", target_stats["max_hp"]) + healed)
                msg += f"\n💚 {target_player['name']} hồi {healed} HP."
                if boss and target_player is player and uid in boss.get("hp_by", {}):
                    boss["hp_by"][uid] = target_player["hp"]

            elif stat == "mana":
                recovered = int(target_stats["mana"] * amt / 100) if is_percent else amt
                target_player["mana"] = min(target_stats["mana"], target_player.get("mana", target_stats["mana"]) + recovered)
                msg += f"\n🔋 {target_player['name']} hồi {recovered} mana."
            elif stat == "stamina":
                recovered = int(target_stats["stamina"] * amt / 100) if is_percent else amt
                target_player["stamina"] = min(target_stats["stamina"], target_player.get("stamina", target_stats["stamina"]) + recovered)
                msg += f"\n🔋 {target_player['name']} hồi {recovered} thể lực."
            elif stat == "ammo_refill":
                target_player["c_ammo"] = 6
                msg += f"\n🔫 {target_player['name']} đã nạp đầy 6 viên đạn!"
                continue
            else:
                buff_data = {
                    "stat": stat,
                    "amount": amt,
                    "is_percent": is_percent,
                    "duration": duration
                }

                target_player["active_buffs"].append(buff_data.copy())
                label = EFFECT_LABELS_VI.get(stat, stat)
                msg += f"\n🛡️ Buff {label} +{amt}{'%' if is_percent else ''} ({duration} lượt) cho {target_player['name']}."


                # Nếu target có companion, buff cho companion luôn
                companion_info = target_player.get("battle_companion")
                if companion_info:
                    companion = companion_info.get("data")
                    if companion and companion.get("hp", calculate_companion_full_stats(companion)["max_hp"]) > 0:
                        companion.setdefault("active_buffs", []).append(buff_data.copy())
                        msg += f"\n🤝 Companion **{companion.get('name', '???')}** của {target_player['name']} cũng được buff {label}!"

        if boss and uid in boss.get("hp_by", {}) and boss["hp_by"][uid] > 0:
            msg += boss_counter_attack(uid, boss)
            regen_stamina = stats.get("stamina_regen", 0)
            regen_mana = stats.get("mana_regen", 0)

            player["stamina"] = min(base_stats["stamina"], player.get("stamina", base_stats["stamina"]) + 50 + regen_stamina)
            player["mana"] = min(base_stats["mana"], player.get("mana", base_stats["mana"]) + regen_mana)

        msg += f"Công vật lý: {stats['phys_atk']} / Công phép: {stats['magic_atk']}"
        reduce_active_buffs(player)

        if companion_info := player.get("battle_companion"):
            reduce_active_buffs(companion_info["data"])
        reduce_active_buffs(boss)

        await interaction.response.send_message(f"✨ Bạn dùng **{skill['name']}**.\n" + msg)
        return


    # ===== Tấn công
    if skill["type"] == "phys":
        if player["stamina"] < skill["stamina_cost"]:
            await interaction.response.send_message("❗ Không đủ stamina.", ephemeral=show)
            return
        player["stamina"] -= skill["stamina_cost"]
        base_dmg = stats["phys_atk"] * skill["scale"] * (stats["weapon_damage"] / 100)
        is_crit = random.random() < stats.get("crit_rate", 0) / 100
        damage = int(base_dmg * (stats.get("crit_dmg", 1.5) if is_crit else 1))
    elif skill["type"] == "magic":
        if player["mana"] < skill["mana_cost"]:
            await interaction.response.send_message("❗ Không đủ mana.", ephemeral=show)
            return
        player["mana"] -= skill["mana_cost"]
        damage = int(stats["magic_atk"] * skill["scale"] * (stats["weapon_damage"] / 100))
    else:
        await interaction.response.send_message("❗ Loại kỹ năng không hợp lệ.", ephemeral=show)
        return

    msg = f"✨ Bạn dùng **{skill['name']}**."
    if skill["weapon_type"] == "revolver":
        msg += f"\n🔫 Bạn bắn súng, còn lại {player['c_ammo']} đạn."
    if not boss or uid in boss.get("hp_by", {}) and boss["hp_by"][uid] <= 0:
        await interaction.response.send_message("❗ Không có boss hoặc bạn đã bị hạ.", ephemeral=show)
        return

    boss_stats = calculate_boss_attributes_full(boss)

    # Né đòn
    hit_chance = stats.get("accuracy", 100) / (stats.get("accuracy", 100) + boss_stats.get("evasion", 0))
    if random.random() > hit_chance:
        msg += f"😵 Boss **{boss['name']}** đã né đòn!"
        msg += boss_counter_attack(uid, boss)
        regen_stamina = stats.get("stamina_regen", 0)
        regen_mana = stats.get("mana_regen", 0)

        player["stamina"] = min(base_stats["stamina"], player.get("stamina", base_stats["stamina"]) + 50 + regen_stamina)
        player["mana"] = min(base_stats["mana"], player.get("mana", base_stats["mana"]) + regen_mana)

        await interaction.response.send_message(msg)
        return

    # Kháng
    if skill["type"] == "phys":
        boss_def = boss_stats["phys_def"]
        pen = stats.get("phys_pen", 0)
    else:
        boss_def = boss_stats["magic_def"]
        pen = stats.get("magic_pen", 0)

    if "debuff" in skill:
        boss.setdefault("active_buffs", [])
        for debuff in skill["debuff"]:
            label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
            effect_res = stats.get("effect_res", 1)
            chance = effect_res / 100
            if random.random() < chance:
                msg += f"\n🛡️ Boss **{boss['name']}** đã kháng hiệu ứng **{label}**!"

                continue  # Bỏ qua debuff này

            boss["active_buffs"].append({
                "stat": debuff["stat"],
                "amount": debuff["amount"],
                "is_percent": debuff.get("is_percent", False),
                "duration": debuff.get("duration", 1),
                "source_uid": uid  # 👈 Gắn người dùng gây debuff
            })
            msg += f"\n🧪 Boss bị giảm {label} {debuff['amount']} ({debuff['duration']} lượt)"



    reduction = calculate_damage_reduction(boss_def, pen)
    final_dmg = int(damage * (1 - reduction))

    # Lá chắn
    barrier = boss.get("magic_barrier", 0)
    if barrier > 0:
        if final_dmg <= barrier:
            boss["magic_barrier"] -= final_dmg
            msg += f"\n🛡️ Bị hấp thụ (còn {boss['magic_barrier']})."
            final_dmg = 0
        else:
            boss["magic_barrier"] = 0
            final_dmg -= barrier
            msg += "\n🛡️ Lá chắn bị phá vỡ!"

    if final_dmg > 0:
        boss["current_hp"] -= final_dmg

    boss.setdefault("hit_by", {})[uid] = boss["hit_by"].get(uid, 0) + final_dmg
    boss["last_hit_by"] = uid
    boss.setdefault("hp_by", {})[uid] = base_stats["max_hp"]

    # Hút máu/mana
    lifesteal = int(final_dmg * stats.get("lifesteal_percent", 0) / 100)
    manasteal = int(final_dmg * stats.get("manasteal_percent", 0) / 100)
    player["hp"] = min(base_stats["max_hp"], player.get("hp", base_stats["max_hp"]) + lifesteal)
    player["mana"] = min(base_stats["mana"], player.get("mana", base_stats["mana"]) + manasteal)

    if boss and "active_buffs" in boss:
        total_hp_loss = 0

        for buff in boss["active_buffs"]:
            if buff["stat"] == "hp":
                amt = buff["amount"]
                is_percent = buff.get("is_percent", False)
                hp_loss = 0

                source_uid = buff.get("source_uid")
                sen_limit = 999999  # mặc định không giới hạn

                if source_uid and source_uid in players:
                    source_stats = calculate_attributes(players[source_uid])
                    sen = source_stats.get("sen", 5)
                    sen_limit = sen * 50

                if is_percent:
                    raw_loss = int(boss_stats["max_hp"] * amt / 100)
                else:
                    raw_loss = int(amt)

                # ⚠️ Áp dụng giới hạn
                hp_loss = min(raw_loss, sen_limit)

                if source_uid:
                    boss.setdefault("hit_by", {})
                    boss["hit_by"][source_uid] = boss["hit_by"].get(source_uid, 0) - hp_loss

                total_hp_loss += hp_loss

        if total_hp_loss < 0:
            boss["current_hp"] += total_hp_loss
            msg += f"\n☠️ Boss **{boss['name']}** mất {abs(total_hp_loss)} HP từ debuff!"

    msg += f"\n🔥 Gây {final_dmg} sát thương lên **{boss['name']}**!"
    if lifesteal:
        msg += f"\n❤️ Hút {lifesteal} máu!"
    if manasteal:
        msg += f"\n💠 Hút {manasteal} mana!"

    # Check boss die
    if boss["current_hp"] <= 0:
        msg += handle_boss_defeated(boss, boss_type)
        save_players()  # 👈 thêm dòng này
        await interaction.response.send_message(msg)
        return

    # Companion
    companion_info = player.get("battle_companion")
    if companion_info:
        comp = companion_info["data"]
        if comp and comp.get("hp", calculate_companion_full_stats(comp)["max_hp"]) > 0:
            msg += companion_attack(comp, boss, player)
            if boss["current_hp"] <= 0:
                msg += handle_boss_defeated(boss, boss_type)
                save_players()  # 👈 thêm dòng này
                await interaction.response.send_message(msg)
                return
    msg += boss_counter_attack(uid, boss)
    if player.get("hp", 0) <= 0 and boss.get("battle_tower", False):
        msg += "\n💀 Bạn đã bị đánh bại bởi boss!"
        if "battle_tower_boss" in player:
            del player["battle_tower_boss"]

        current_level = player.get("challenge_level", 1)
        player["highest_challenge_level"] = max(player.get("highest_challenge_level", 1), current_level)

        if current_level > 10:
            player["challenge_level"] = current_level - 10
            msg += f"\n📉 **Tầng thử thách bị giảm xuống còn {player['challenge_level']}**."
        else:
            msg += "\n🏳️ Boss đã biến mất."

        save_players()
        await interaction.response.send_message(msg)
        return

    regen_stamina = stats.get("stamina_regen", 0)
    regen_mana = stats.get("mana_regen", 0)

    player["stamina"] = min(base_stats["stamina"], player.get("stamina", base_stats["stamina"]) + 50 + regen_stamina)
    player["mana"] = min(base_stats["mana"], player.get("mana", base_stats["mana"]) + regen_mana)

    reduce_active_buffs(player)
    if companion_info:
        reduce_active_buffs(comp)
    reduce_active_buffs(boss)
    await interaction.response.send_message(msg, delete_after=20)


def boss_counter_attack(uid, boss_obj):
    global players

    if not boss_obj:
        return ""

    # ======= B1: Tìm mục tiêu còn sống ========
    alive_targets = []
    for uid in boss_obj.get("hp_by", {}):
        player_data = players.get(uid)
        if not player_data:
            continue

        # Nếu người chơi còn sống
        if boss_obj["hp_by"].get(uid, 0) > 0:
            alive_targets.append((uid, "player"))

        # Nếu companion còn sống
        companion_info = player_data.get("battle_companion", {})
        comp = companion_info.get("data")
        if comp:
            comp_hp = comp.get("hp", calculate_companion_full_stats(comp)["max_hp"])
            if comp_hp > 0:
                alive_targets.append((uid, "companion"))

    if not alive_targets:
        return ""

    # ======= B2: Tính aggro để rút thăm ========
    weights = []
    for uid, target_type in alive_targets:
        if target_type == "player":
            aggro = calculate_attributes(players[uid]).get("aggro", 100)
        else:
            comp = players[uid].get("battle_companion", {}).get("data")
            aggro = calculate_companion_full_stats(comp).get("aggro", 100) if comp else 0
        weights.append(aggro)

    if not weights or sum(weights) == 0:
        return ""
    # ======= B3: Random mục tiêu ========
    victim_uid, target_type = random.choices(alive_targets, weights=weights, k=1)[0]
    victim_data = players[victim_uid]
    msg = ""

    # ======= B4: Gây sát thương ========
    boss_stats = calculate_boss_attributes_full(boss_obj)
    atk_type = boss_obj.get("atk_type", "physical")
    boss_atk = boss_stats["phys_atk"] if atk_type == "physical" else boss_stats["magic_atk"]
    boss_accuracy = boss_stats.get("accuracy", 100)
    dmg = random.randint(int(boss_atk * 0.8), int(boss_atk * 1.2))
    # Chỉ vật lý mới có thể chí mạng
    if atk_type == "physical":
        crit_rate = boss_stats.get("crit_rate", 0)
        crit_dmg = boss_stats.get("crit_dmg", 1.5)
        is_crit = random.random() < crit_rate / 100
        if is_crit:
            dmg = int(dmg * (crit_dmg/100))
            msg += " 💥 *Chí mạng!*"

    if target_type == "player":
        stats = calculate_attributes(victim_data)
        evasion = stats.get("evasion", 0)
        hit_chance = boss_accuracy / (boss_accuracy + evasion)
        if random.random() > hit_chance:
            msg = f"\n🌀 Boss cố gắng tấn công **{victim_data['name']}** nhưng bị né tránh!"
            # Hồi stamina nếu là dancer
            if victim_data.get("class") == "dancer":
                base_stats = calculate_attributes(victim_data)
                max_stamina = base_stats.get("stamina", 100)
                current_stamina = victim_data.get("stamina", max_stamina)
                new_stamina = min(max_stamina, current_stamina + 60)
                victim_data["stamina"] = new_stamina
                msg += f"\n💃 Bản năng vũ công đã hồi phục thêm {new_stamina - current_stamina} thể lực!"
            return msg

        # Miễn nhiễm vật lý
        if atk_type == "physical":
            if any(buff.get("stat") == "physical_immune" for buff in victim_data.get("active_buffs", [])):
                msg += f"\n🛡️ **{victim_data['name']}** miễn nhiễm với sát thương vật lý!"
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
        boss_obj["hp_by"][victim_uid] -= hp_loss
        boss_obj["hp_by"][victim_uid] = max(0, boss_obj["hp_by"][victim_uid])

        msg += f"\n☠️ Boss phản công **{victim_data['name']}** gây {dmg} sát thương"
        msg += f" (khiên phép chặn {absorbable}, tiêu hao {absorbable} mana)"
        msg += f", mất {hp_loss} HP!" if hp_loss > 0 else ", không mất HP!"
        # Hút máu
        lifesteal_percent = boss_stats.get("lifesteal_percent", 0)
        lifesteal_amount = int(hp_loss * lifesteal_percent / 100)
        boss_obj["current_hp"] = min(boss_obj["current_hp"] + lifesteal_amount, boss_stats["max_hp"])
        if lifesteal_amount > 0:
            msg += f"\n🩸 Boss hồi {lifesteal_amount} HP nhờ hiệu ứng hút máu!"


        if hp_loss > 0:
            boss_obj.setdefault("damage_to_players", {})
            boss_obj["damage_to_players"][victim_uid] = boss_obj["damage_to_players"].get(victim_uid, 0) + hp_loss

        # Gắn debuff từ boss nếu có
        debuffs = boss_obj.get("debuffs", [])
        effect_hit = 100
        effect_res = stats.get("effect_res", 0)
        chance_to_apply = effect_hit / (effect_hit + effect_res + 1)
        for debuff in debuffs:
            if random.random() <= chance_to_apply:
                victim_data.setdefault("active_buffs", []).append({
                    "stat": debuff["stat"],
                    "amount": debuff["amount"],
                    "duration": debuff.get("duration", 2)
                })
                label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
                msg += f"\n💢 **{victim_data['name']}** bị ảnh hưởng bởi hiệu ứng `{label}` trong {debuff.get('duration', 2)} lượt!"


        # Phản đòn từ người chơi
        if boss_obj["hp_by"][victim_uid] > 0:
            counter = stats.get("counter", 0)
            resist = boss_stats.get("counter_resist", 0)
            counter_dmg = max(0, counter - resist)
            if counter_dmg > 0:
                boss_obj.setdefault("mana", boss_stats.get("mana", 0))
                absorbable = min(counter_dmg, boss_stats.get("magic_barrier", 0), boss_obj["mana"])
                boss_obj["mana"] -= absorbable
                raw_hp_loss = max(0, counter_dmg - absorbable)

                reduction = calculate_damage_reduction(boss_stats.get("phys_def", 0), stats.get("phys_pen", 0))
                hp_loss = int(raw_hp_loss * (1 - reduction))

                boss_obj["current_hp"] -= hp_loss
                msg += f"\n🔁 **{victim_data['name']}** phản kích lại Boss gây {int(counter_dmg)} sát thương!"
                if absorbable > 0:
                    msg += f" (khiên phép boss chặn {int(absorbable)}, tiêu hao {int(absorbable)} mana)"
                msg += f", boss mất {hp_loss} HP!" if hp_loss > 0 else ", boss không mất HP!"

                if boss_obj["current_hp"] <= 0:
                    msg += handle_boss_defeated(boss_obj, "ultimate" if boss_obj == ultimate_boss_active else "normal")
                    return msg
        else:
            msg += f"\n💀 **{victim_data['name']}** đã bị hạ gục!"

    else:  # companion
        comp = victim_data.get("battle_companion", {}).get("data")
        stats = calculate_companion_full_stats(comp)
        evasion = stats.get("evasion", 0)
        hit_chance = boss_accuracy / (boss_accuracy + evasion)
        if random.random() > hit_chance:
            return f"\n🌀 Boss cố gắng tấn công đồng hành **{comp['name']}** của **{victim_data['name']}** nhưng bị né tránh!"

        # Miễn nhiễm vật lý
        if atk_type == "physical":
            if any(buff.get("stat") == "physical_immune" for buff in comp.get("active_buffs", [])):
                msg += f"\n🛡️ Đồng hành **{comp['name']}** miễn nhiễm với sát thương vật lý!"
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

        msg += f"\n☠️ Boss phản công đồng hành **{comp['name']}** của **{victim_data['name']}** gây {dmg} sát thương"
        msg += f" (khiên phép chặn {absorbable}, tiêu hao {absorbable} mana)"
        msg += f", mất {hp_loss} HP!" if hp_loss > 0 else ", không mất HP!"
        # Hút máu
        lifesteal_percent = boss_stats.get("lifesteal_percent", 0)
        lifesteal_amount = int(hp_loss * lifesteal_percent / 100)
        boss_obj["current_hp"] = min(boss_obj["current_hp"] + lifesteal_amount, boss_stats["max_hp"])
        if lifesteal_amount > 0:
            msg += f"\n🩸 Boss hồi {lifesteal_amount} HP nhờ hiệu ứng hút máu!"

                # Gắn debuff từ boss nếu có
        debuffs = boss_obj.get("debuffs", [])
        effect_hit = boss_stats.get("effect_hit", 100)
        effect_res = stats.get("effect_res", 0)
        chance_to_apply = effect_hit / (effect_hit + effect_res + 1)
        for debuff in debuffs:
            if random.random() <= chance_to_apply:
                comp.setdefault("active_buffs", []).append({
                    "stat": debuff["stat"],
                    "amount": debuff["amount"],
                    "duration": debuff.get("duration", 2)
                })
                label = EFFECT_LABELS_VI.get(debuff["stat"], debuff["stat"])
                msg += f"\n💢 Đồng hành **{comp['name']}** bị ảnh hưởng bởi hiệu ứng `{label}` trong {debuff.get('duration', 2)} lượt!"


        if comp["hp"] <= 0:
            msg += f"\n💀 Đồng hành **{comp['name']}** đã bị hạ gục!"
    # Boss tự nhận buff (nếu có)
    buffs = boss_obj.get("buffs", [])
    for buff in buffs:
        boss_obj.setdefault("active_buffs", []).append({
            "stat": buff["stat"],
            "amount": buff["amount"],
            "duration": buff.get("duration", 3)
        })
        label = EFFECT_LABELS_VI.get(buff["stat"], buff["stat"])
        msg += f"\n✨ Boss được cường hóa `{label} +{buff['amount']}` trong {buff.get('duration', 1)} lượt!"


    return msg

def handle_boss_defeated(boss_obj, boss_type):
    global boss_active, ultimate_boss_active, players
    msg = f"\n🏆 Boss **{boss_obj['name']}** đã bị tiêu diệt!"

    killer = boss_obj.get("last_hit_by")
    if killer and killer in players:
        msg += f"\n💥 **{players[killer]['name']}** là người kết liễu!"
    if not boss_obj.get("battle_tower"):
        wanted_to_remove = None 
        for wanted in wanted_list:
            if wanted["id"] == boss_obj.get("id"):
                players[killer]["gold"] += wanted["gold"]
                players[killer]["gem"] += wanted["gem"]
                players[killer]["bounty"] = players[killer].get("bounty", 0) + 1  # 👈 Thêm bounty
                msg += f"\n🏅 **{players[killer]['name']}** nhận thêm **{wanted['gold']} vàng**, **{wanted['gem']} 💎 gem** và tăng **Bounty +1** vì tiêu diệt boss truy nã!"
                wanted_to_remove = wanted
                break  # dừng ngay vì đã tìm thấy

        if wanted_to_remove:
            wanted_list.remove(wanted_to_remove)

    total_dmg = sum(boss_obj.get("hit_by", {}).values())
    reward_xp = boss_obj["xp"]
    reward_gold = boss_obj["gold"]

    for pid, dmg in boss_obj.get("hit_by", {}).items():
        if dmg <= 0 or pid not in players:
            continue
        p = players[pid]
        ratio = dmg / total_dmg
        raw_gain_xp = int(reward_xp * ratio)
        raw_gain_gold = int(reward_gold * ratio)
        gain_xp = raw_gain_xp
        gain_gold = raw_gain_gold
        # 💎 Nếu boss có phần thưởng gem
        gain_gem = 0
        if boss_obj.get("gem"):
            total_gem = boss_obj.get("gem", 0)
            gain_gem = int(total_gem)

        level_up_msg = ""

        if boss_obj.get("battle_tower"):
            current_floor = boss_obj.get("floor")
            if (current_floor > 300):
                gain_xp = gain_gold = gain_gem = 0
            # Luôn tăng challenge_level lên tầng tiếp theo sau khi thắng
            p["challenge_level"] = current_floor + 1
            msg += f"\n📈 **{p['name']}** đã tiến lên **Tầng {p['challenge_level']}** của Battle Tower!"

            # Cập nhật highest nếu cần
            if p["challenge_level"] > p.get("highest_challenge_level", 1):
                p["highest_challenge_level"] = p["challenge_level"]

            # Nếu đánh tầng cũ (tức là không phải tầng cao nhất mình từng đến) → không thưởng
            if current_floor < p["highest_challenge_level"] - 1:
                gain_xp = gain_gold = gain_gem = 0
                msg += f"\n⚠️ **{p['name']}** đang đánh tầng cũ (**{current_floor} < {p['highest_challenge_level'] - 1}**) nên không nhận XP/vàng."

            # Xoá boss nếu cần
            if "battle_tower_boss" in p:
                del p["battle_tower_boss"]


        # Sau khi xử lý, mới cộng XP/vàng
# 🎯 Nếu chưa max level, cộng XP thường
        if gain_xp > 0:
            if p["level"] < 300:
                p["xp"] += gain_xp
            else:
                p["potential_xp"] = p.get("potential_xp", 0) + gain_xp
        if gain_gem > 0:
            p["gem"] += gain_gem

        if gain_gold > 0:
            p["gold"] += gain_gold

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
        if gain_xp > 0 or gain_gold > 0 or gain_gem > 0:
            reward_str = f"{gain_xp} XP và {gain_gold} vàng"
            if gain_gem > 0:
                reward_str += f", {gain_gem} 💎 gem"
            msg += f"\n🎉 **{p['name']}** nhận {reward_str}!{level_up_msg}"

        # 🎓 Đồng hành cũng nhận XP
        companion_info = p.get("battle_companion")
        if companion_info:
            comp = companion_info["data"]
            msg += give_companion_exp(comp, gain_xp)


        # 🎁 Loot
        loot = get_random_loot_for_boss(boss_obj, uid=pid, player_stats=calculate_attributes(p), players=players)
        if loot:
            p.setdefault("inventory", []).extend(loot)
            msg += f"\n🎁 **{p['name']}** nhận vật phẩm:"
            for item in loot:
                msg += f"\n{format_equipment(item)}"

    # 🛡️ Tank thưởng thêm vàng
    damage_to_players = boss_obj.get("damage_to_players", {})
    if damage_to_players:
        tank_id = max(damage_to_players, key=damage_to_players.get)
        if tank_id in players:
            tank_player = players[tank_id]
            bonus_gold = int(damage_to_players[tank_id] * 0.5)
            tank_player["gold"] += bonus_gold
            msg += f"\n🛡️ **{tank_player['name']}** đã chịu nhiều sát thương nhất và nhận thêm 💰 {bonus_gold} vàng!"

    # Reset boss
    if boss_type == "ultimate":
        ultimate_boss_active = None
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
@app_commands.describe(class_name="Tên class muốn chọn (mage, warrior, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter)")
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
        "tank": "vit",
        "pathfinder": "lck",
        "oracle": "sen",
        "archer": "dex",
        "wuxia": "str",
        "xianxia": "sen",
        "jiangwu": "str",
        "dancer": "dex",
        "hunter": "dex"
    }

    weapon_map = {
        "warrior": "sword",
        "tank": "shield",
        "mage": "staff",
        "rogue": "dagger",
        "pathfinder": "dagger",
        "oracle": "book",
        "archer": "bow",
        "wuxia": "blade",
        "xianxia": "staff",
        "jiangwu": "spear",
        "dancer": "chakram",
        "hunter": "revolver"
    }

    if class_name not in valid_classes:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: mage, warrior, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter", ephemeral=True)
        return

    p = players[uid]
    if p.get("class") == class_name:
        await interaction.response.send_message("⚠️ Bạn đã ở class này rồi.", ephemeral=True)
        return

    if p.get("class_changed", False):
        if p["gold"] < 500000:
            await interaction.response.send_message("❌ Bạn không đủ 500,000 vàng để đổi class.", ephemeral=True)
            return
        p["gold"] -= 500000
        msg = f"🔁 Đã đổi class thành **{class_name.upper()}** với giá 500,000 vàng!"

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

    # Trang bị thông thường (armor, glove, weapon, ...)
    previous = equipped.get(slot)
    item["unlocked"] = False  # 🔒 Khóa trang bị khi đeo
    equipped[slot] = item
    del inv[index]

    msg = f"✅ Đã trang bị `{item['item_id']}` vào ô **{slot}**."
    if previous:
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
    if "battle_tower_boss" in players[uid]:
        await interaction.response.send_message("🏰 Bạn đang trong Battle Tower, không thể nghỉ ngơi!", ephemeral=True)
        return
    # Hồi đầy trạng thái
    attr = calculate_attributes(players[uid])
    players[uid]["hp"] = attr["max_hp"]
    players[uid]["mana"] = attr["mana"]
    players[uid]["stamina"] = attr["stamina"]
    players[uid]["c_ammo"] = attr["ammo"]
    players[uid]["active_buffs"] = []
    # Hồi cho đồng hành nếu có
    companion_info = players[uid].get("battle_companion")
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
@app_commands.describe(class_name="Tên class (warrior, mage, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter)")
async def passives_list(interaction: discord.Interaction, class_name: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    class_name = class_name.lower()
    if class_name not in ["warrior", "mage", "rogue", "tank", "pathfinder", "oracle", "archer", "wuxia", "xianxia", "jiangwu", "dancer", "hunter"]:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: warrior, mage, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia, jiangwu, dancer, hunter", ephemeral=True)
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
            desc = s.get("desc", "Không có mô tả.")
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

    allowed_types = {"phys", "magic", "support"}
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
        "tank": "Đỡ đòn",
        "pathfinder": "Người dẫn đường",
        "oracle": "Tiên tri",
        "archer": "Xạ thủ",
        "wuxia": "Hiệp khách",
        "xianxia": "Tu chân",
        "jiangwu": "Võ tướng",
        "dancer": "Vũ công",
        "hunter": "Thợ săn"
    }.get(p.get("class", "unemployed"), "Không rõ")

    stats = f"🔰 **{p['name']}** - Cấp {p.get('level', 1)}\n"
    stats += f"🎯 Nghề nghiệp: {class_vi}\n"
    stats += f"⭐ XP: {p.get('xp', 0)} / {attr['xp_required']} | 💰 Vàng: {p.get('gold', 0)}\n"
    stats += f"💎 Đá quý: {p.get('gem', 0)}\n"
    stats += f"📌 Điểm thuộc tính chưa dùng: {p.get('unspent_points', 0)}\n"
    # Tính tổng bonus từ trang bị đã giám định
    total_bonus = {"str": 0, "dex": 0, "vit": 0, "int": 0, "lck": 0, "sen": 0}
    # ➕ Cộng thêm bonus từ kỹ năng bị động
    for skill_id, level in p.get("passive_skills", {}).items():
        skill = passive_skills.get(skill_id) or advance_passives.get(skill_id)
        if not skill:
            continue
        effects = skill.get("effects_per_level", {})
        for key in ["str", "dex", "vit", "int", "lck", "sen"]:
            if key in effects:
                total_bonus[key] += effects[key] * level
        # ... (vẫn là đoạn cộng từ passive)
    for item in p.get("equipped_items", {}).values():
        if not isinstance(item, dict):
            continue
        bonus = item.get("bonus", {})
        for key in total_bonus:
            total_bonus[key] += bonus.get(key, 0)

    # 👉 Thêm dòng này:
    for stat in total_bonus:
        total_bonus[stat] += attr.get(stat + "_from_ring", 0)


    stats += ("📊 **Chỉ số cơ bản:**\n"
            f"➡️ Sức mạnh (STR): {p['str']} (+{int(total_bonus['str'])})\n"
            f"➡️ Nhanh nhẹn (DEX): {p['dex']} (+{int(total_bonus['dex'])})\n"
            f"➡️ Thể lực (VIT): {p['vit']} (+{int(total_bonus['vit'])})\n"
            f"➡️ Trí lực (INT): {p['int']} (+{int(total_bonus['int'])})\n"
            f"➡️ May mắn (LCK): {p['lck']} (+{int(total_bonus['lck'])})\n"
            f"➡️ Cảm nhận (SEN): {p['sen']} (+{int(total_bonus['sen'])})\n"
            )

    stats += ("\n🧮 **Thuộc tính chiến đấu:**\n"
    f"❤️ HP: {int(p.get('hp', attr['max_hp']))} / {int(attr['max_hp'])}\n"
    f"🛡️ Phòng thủ vật lý: {int(attr.get('phys_def', 0))}\n"
    f"🪄 Phòng thủ phép: {int(attr.get('magic_def', 0))}\n"
    f"🗡️ Sát thương vũ khí: {int(attr.get('weapon_damage', 0))}\n"
    f"⚔️ Tấn công vật lý: {int(attr['phys_atk'])}\n"
    f"🔥 Tấn công phép: {int(attr['magic_atk'])}\n"
    f"💢 Tỉ lệ chí mạng: {round(attr['crit_rate'], 3)}%\n"  # giữ lại 3 số lẻ cho độ chính xác
    f"💥 Sát thương chí mạng: x{round(attr['crit_dmg'], 4)}\n"  # vẫn giữ thập phân
    f"🌀 Khiên phép: {int(attr['magic_barrier'])}\n"
    f"💨 Tốc độ: {int(attr['speed'])}\n"
    f"🧠 Mana: {int(attr['mana'])}\n"
    f"💪 Stamina: {int(attr['stamina'])}\n"
    f"🎯 Chính xác: {int(attr['accuracy'])}\n"
    f"🩸 Né tránh: {int(attr['evasion'])}\n"
    f"🔁 Phản kích: {int(attr['counter'])}\n"
    f"⛔ Kháng phản kích: {int(attr['counter_resist'])}\n"
    f"🧬 Kháng hiệu ứng: {round(attr.get('effect_res', 0), 3)}%\n"
    f"🗡️ Xuyên giáp vật lý: {int(attr.get('phys_pen', 0))}\n"
    f"🔮 Xuyên giáp phép: {int(attr.get('magic_pen', 0))}\n"
    f"❤️‍🩹 Hút HP: {round(attr.get('lifesteal_percent', 0), 2)}%\n"
    f"🔋 Hút MP: {round(attr.get('manasteal_percent', 0), 2)}%\n")


    if "owned_skills" in p:
        skills = [skills_data[k]['name'] for k in p['owned_skills'] if k in skills_data]
        stats += "\n📘 Kỹ năng đã học:\n" + "\n".join(f"🔹 {s}" for s in skills)
    await interaction.response.send_message(stats, ephemeral=True)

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
        color=0x00CED1  # Màu tổng thể cho embed
    )

    slot_names = {
        "weapon": "Vũ khí",
        "armor": "Giáp",
        "helmet": "Mũ",
        "glove": "Găng tay",
        "boots": "Giày",
        "ring1": "Nhẫn",
        "ring2": "Nhẫn",
        "ring3": "Nhẫn",
        "ring4": "Nhẫn"
    }

    for slot, item in equipped.items():
        if item.get("type") != "equip":
            continue

        name = item.get("item_id", "???")
        rarity = item.get("rarity", "common")
        color_name = RARITY_COLORS.get(rarity, "Trắng")
        power = item.get("power", 1)
        identified = item.get("identify_count", 0)
        bonus = item.get("bonus", {})
        level = item.get("level", 0)
        stars = f"{level} ⭐" if level > 0 else ""
        value = f"{name} - {color_name} +{power} {stars}".strip()

        if identified > 0 and bonus:
            stat_names = {"str": "STR", "dex": "DEX", "int": "INT", "vit": "VIT", "lck": "LCK"}
            stats_text = ", ".join(f"{stat_names.get(k, k.upper())} +{v}" for k, v in bonus.items())
            value += f"\n✨ {stats_text}"
        elif identified == 0:
            value += "\n🔒 Chưa giám định"

        embed.add_field(
            name=f"🔹 {slot_names.get(slot, slot)}",
            value=value,
            inline=False
        )

    await interaction.response.send_message(embed=embed, ephemeral=True)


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
    if uid not in players or tid not in players:
        return await interaction.response.send_message("❗ Cả hai phải có nhân vật.", ephemeral=True)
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

    # Bắt đầu trận
    p1, p2 = players[uid], players[tid]
    stats1, stats2 = calculate_attributes(p1), calculate_attributes(p2)
    comp1 = p1.get("battle_companion", {}).get("data")
    comp2 = p2.get("battle_companion", {}).get("data")
    stats1c = calculate_companion_full_stats(comp1) if comp1 else None
    stats2c = calculate_companion_full_stats(comp2) if comp2 else None

    entities = [(uid, stats1)]
    if comp1: entities.append((uid+"_comp", stats1c))
    entities += [(tid, stats2)]
    if comp2: entities.append((tid+"_comp", stats2c))
    turn_order = sorted(entities, key=lambda x: x[1]["speed"], reverse=True)
    queue = [e[0] for e in turn_order]

    battle_id = f"{uid}_{tid}_{random.randint(1000,9999)}"
    battles[battle_id] = {
        "players": [uid, tid],
        "turn_queue": queue,
        "turn_index": 0,
        "hp":    {e[0]: e[1]["max_hp"] for e in entities},
        "mana":  {e[0]: e[1]["mana"]   for e in entities},
        "barrier": {e[0]: e[1].get("magic_barrier",0) for e in entities},
        "active_buffs": {e[0]: [] for e in entities},
        "stats": {e[0]: e[1] for e in entities},
        "names": {uid: p1["name"], tid: p2["name"]}
    }
    if comp1: battles[battle_id]["names"][uid+"_comp"] = comp1["name"]
    if comp2: battles[battle_id]["names"][tid+"_comp"] = comp2["name"]

    await interaction.edit_original_response(
        content=f"⚔️ Trận đấu **{p1['name']}** vs **{p2['name']}** đã bắt đầu!", view=None
    )
    await start_next_turn(interaction.client, battle_id)


async def start_next_turn(client, battle_id):
    battle = battles.get(battle_id)
    if not battle: return
    tq = battle["turn_queue"]; ti = battle["turn_index"]
    current = tq[ti]; battle["turn_index"] = (ti+1)%len(tq)
    uid = current.replace("_comp","")
    is_comp = current.endswith("_comp")

    # Kiểm tra kết thúc
    alive = [e for e,hp in battle["hp"].items() if hp>0 and not e.endswith("_comp")]
    if len(alive) < 2:
        winner = alive[0] if alive else None
        if winner:
            loser = [u for u in battle["players"] if u!=winner][0]
            await announce_client(client, f"🏆 **{battle['names'][winner]}** thắng **{battle['names'][loser]}**!")
        del battles[battle_id]
        return

    member = await client.fetch_user(int(uid))
    if is_comp:
        msg = companion_attack_pvp(uid, battle)
        await send_battle_update(member, msg)
        await start_next_turn(client, battle_id)
    else:
        view = SkillView(uid, battle_id)
        emb = discord.Embed(
            title=f"🔁 Lượt của {battle['names'][current]}",
            description="Chọn kỹ năng hoặc đầu hàng.",
            color=0x00ff00
        ).set_footer(text="Timeout 30s")
        await member.send(embed=emb, view=view)


class SkillView(View):
    def __init__(self, uid, battle_id):
        super().__init__(timeout=30)
        self.uid, self.battle_id = uid, battle_id
        skills = players[uid].get("equipped_skills", [None]*4)
        for i, sk in enumerate(skills, start=1):
            if sk:
                skl = skills_data.get(sk)
                if skl:
                    self.add_item(PSkillButton(skl["name"], uid, battle_id, i))
        self.add_item(SurrenderButton(uid, battle_id))

    async def on_timeout(self):
        # tự động đầu hàng
        b = battles.get(self.battle_id)
        if not b: return
        b["players"].remove(self.uid)
        winner = b["players"][0]
        del battles[self.battle_id]
        await announce_client(self.children[0].view.client, f"⌛ {players[self.uid]['name']} bỏ lỡ lượt, xử thua. **{players[winner]['name']}** thắng!")


class PSkillButton(Button):
    def __init__(self, label, uid, battle_id, slot):
        super().__init__(label=label, style=discord.ButtonStyle.primary)
        self.uid = uid
        self.battle_id = battle_id
        self.slot = slot

    async def callback(self, interaction):
        if str(interaction.user.id) != self.uid:
            return await interaction.response.send_message("❌ Không phải lượt của bạn!", ephemeral=True)
        msg = await handle_skill_use_pvp(interaction, self.uid, self.battle_id, self.slot)
        await interaction.response.edit_message(content=msg, view=None)
        await start_next_turn(interaction.client, self.battle_id)


class SurrenderButton(Button):
    def __init__(self, uid, battle_id):
        super().__init__(label="🏳️ Đầu hàng", style=discord.ButtonStyle.danger)
        self.uid, self.battle_id = uid, battle_id

    async def callback(self, interaction):
        if str(interaction.user.id) != self.uid:
            return await interaction.response.send_message("❌ Không phải lượt của bạn!", ephemeral=True)
        b = battles.get(self.battle_id)
        if not b: return
        b["players"].remove(self.uid)
        winner = b["players"][0]
        msg = f"🏳️ **{players[self.uid]['name']}** đầu hàng. **{players[winner]['name']}** thắng!"
        del battles[self.battle_id]
        await interaction.response.edit_message(content=msg, view=None)

async def send_battle_update(user, msg):
    try: await user.send(msg)
    except: pass

async def handle_skill_use_pvp(interaction, uid, battle_id, slot):
    b = battles[battle_id]
    user_data = players[uid]
    enemy_id = [p for p in b["players"] if p != uid][0]
    sk_key = user_data.get("equipped_skills", [None]*4)[slot-1]
    if not sk_key:
        return "❗ Không có kỹ năng nào ở slot này."
    sk = skills_data.get(sk_key)
    if not sk:
        return "❗ Kỹ năng không tồn tại trong dữ liệu."

    user_stats = b["stats"][uid]
    enemy_stats = b["stats"][enemy_id]
    msg = f"✨ **{b['names'][uid]}** dùng **{sk['name']}**\n"

    # Kiểm tra tài nguyên
    if sk["type"] == "magic":
        if b["mana"][uid] < sk["mana_cost"]:
            return "❗ Không đủ mana."
        b["mana"][uid] -= sk["mana_cost"]
    elif sk["type"] == "phys":
        if user_stats["stamina"] < sk["stamina_cost"]:
            return "❗ Không đủ stamina."
        user_stats["stamina"] -= sk["stamina_cost"]
    elif sk["type"] == "support":
        # Hỗ trợ không cần mana/stamina
        pass

    # Giảm buff trước lượt
    b["active_buffs"][uid] = reduce_active_buffs(b["active_buffs"][uid])
    b["active_buffs"][enemy_id] = reduce_active_buffs(b["active_buffs"][enemy_id])

    # Gây sát thương / hồi máu
    if sk["type"] in ["phys", "magic"]:
        atk_stat = "phys_atk" if sk["type"] == "phys" else "magic_atk"
        def_stat = "phys_def" if sk["type"] == "phys" else "magic_def"
        pen_stat = "phys_pen" if sk["type"] == "phys" else "magic_pen"

        attack = user_stats[atk_stat]
        defense = enemy_stats[def_stat]
        pen = user_stats.get(pen_stat, 0)
        scale = sk.get("scale", 1.0)

        damage = max(int(attack * scale * (1 - max(0, defense - pen)/100)), 1)
        blocked = 0

        # Áp dụng barrier nếu có
        if b["barrier"].get(enemy_id, 0) > 0:
            barrier = b["barrier"][enemy_id]
            if damage <= barrier:
                blocked = damage
                b["barrier"][enemy_id] -= damage
                damage = 0
            else:
                blocked = barrier
                damage -= barrier
                b["barrier"][enemy_id] = 0

        b["hp"][enemy_id] = max(0, b["hp"][enemy_id] - damage)
        msg += f"⚔️ Gây **{damage}** sát thương lên **{b['names'][enemy_id]}**"
        if blocked > 0:
            msg += f" (chặn {blocked})"
        msg += "\n"

    elif sk["type"] == "support":
        # Hồi máu
        if "heal" in sk:
            healed = int(user_stats["magic_atk"] * sk["heal"])
            b["hp"][uid] = min(b["hp"][uid] + healed, user_stats["max_hp"])
            msg += f"❤️ Hồi **{healed}** máu cho **{b['names'][uid]}**\n"
        # Barrier
        if "barrier" in sk:
            barrier = int(user_stats["magic_atk"] * sk["barrier"])
            b["barrier"][uid] = b["barrier"].get(uid, 0) + barrier
            msg += f"🛡️ Nhận **{barrier}** khiên phép\n"

    # Debuff/ Buff
    if "debuff" in sk:
        b["active_buffs"][enemy_id].append(sk["debuff"])
        msg += f"💢 Áp dụng hiệu ứng: **{sk['debuff']['id']}** ({sk['debuff']['duration']} lượt)\n"
    if "buff" in sk:
        b["active_buffs"][uid].append(sk["buff"])
        msg += f"✨ Nhận hiệu ứng: **{sk['buff']['id']}** ({sk['buff']['duration']} lượt)\n"

    # Phản đòn
    if enemy_stats.get("counter", 0) > 0 and sk["type"] in ["phys", "magic"]:
        counter_dmg = int(enemy_stats["counter"] * 0.25)
        b["hp"][uid] = max(0, b["hp"][uid] - counter_dmg)
        msg += f"🔁 **{b['names'][enemy_id]}** phản đòn gây **{counter_dmg}** sát thương!\n"

    return msg

async def announce_client(client, msg):
    # đơn giản post ở một channel chung hoặc DM mỗi người
    pass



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


def calculate_damage_reduction(defense, penetration=0, K=4000):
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
            # Dùng như bình thường
            await handle_skill_use(
                interaction,
                slot=self.slot,
                player=self.view_ref.player,
                boss=self.view_ref.boss,
                boss_type=self.view_ref.boss_type,
                target_user=None
            )

class UserTargetSelect(UserSelect):
    def __init__(self, parent_view):
        self.parent_view = parent_view
        super().__init__(placeholder="🔍 Chọn người chơi...", min_values=1, max_values=1)

    async def callback(self, interaction: discord.Interaction):
        if interaction.user != self.parent_view.source_interaction.user:
            await interaction.response.send_message("❗ Bạn không phải người thực hiện thao tác này.", ephemeral=True)
            return

        target_user = self.values[0]

        await handle_skill_use(
            interaction,
            slot=self.parent_view.skill_slot,
            player=self.parent_view.player,
            boss=self.parent_view.boss,
            boss_type=self.parent_view.boss_type,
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

@tree.command(name="skill", description="Dùng kỹ năng trong trận đấu hoặc đánh boss")
@app_commands.describe(boss_type="Loại boss (normal hoặc ultimate)")
async def skill(interaction: discord.Interaction, boss_type: str = "normal"):
    uid = str(interaction.user.id)
    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    boss = ultimate_boss_active if boss_type == "ultimate" else boss_active

    # 🔷 Embed kỹ năng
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
            key = item.get("id") or item.get("name")
            if key in seen_stackables:
                continue
            seen_stackables.add(key)
            total = sum(i.get("amount", 1) for i in inv if (i.get("id") or i.get("name")) == key and i.get("type") != "equip")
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
    await interaction.followup.send(embed=embed, ephemeral=True)

@tree.command(name="forgetskill", description="Quên kỹ năng đã học (chủ động hoặc bị động)")
@app_commands.describe(skill_id="ID kỹ năng muốn quên (xem bằng lệnh /skills)")
async def forgetskill(interaction: discord.Interaction, skill_id: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    skill_id = skill_id.strip()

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
        from rpgbotequipment import give_equipment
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

    item_id = item.get("id")
    item_data = ITEMS_DATA.get(item_id)

    if not item_data:
        await interaction.response.send_message("❗ Không tìm thấy dữ liệu vật phẩm.", ephemeral=True)
        return

    effect = item_data.get("effect")
    amount = item.get("amount", 1)
    attr = calculate_attributes(p)
    msg = ""

    # ======== 🔁 PvP =========
    for battle in battles.values():
        if uid in battle["players"]:
            if battle["turn"] != uid:
                await interaction.response.send_message("⏳ Chưa tới lượt bạn.", ephemeral=True)
                return

            if effect == "heal":
                battle["hp"][uid] = min(attr["max_hp"], battle["hp"][uid] + amount)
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
                await interaction.response.send_message("❌ Vật phẩm này không thể dùng trong PvP.", ephemeral=True)
                return

            # Trừ vật phẩm
            if item["amount"] > 1:
                item["amount"] -= 1
            else:
                del inv[index]

            # Chuyển lượt
            battle["turn"] = [x for x in battle["players"] if x != uid][0]
            p["stamina"] = min(attr["stamina"], p.get("stamina", attr["stamina"]) + 30)
            save_players()
            await interaction.response.send_message(msg)
            return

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
            "tank": ["shield", "sword"],
            "mage": ["staff"],
            "rogue": ["bow", "crossbow", "dagger", "sword"],
            "pathfinder": ["dagger", "bow", "crossbow"],
            "oracle": ["staff", "book"],
            "archer": ["bow", "crossbow"],
            "wuxia": ["sword", "blade", "greatsword", "spear"],
            "xianxia": ["staff", "bow", "sword"],
            "jiangwu": ["spear", "sword", "blade"],
            "dancer": ["sword", "blade", "chakram"],
            "hunter": ["bow", "crossbow", "revolver"]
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
        (i for i, it in enumerate(inv) if it.get("id") == "enchant_scroll" and it.get("amount", 0) > 0),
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

        scroll_index = next((i for i, iitem in enumerate(inv) if iitem.get("id") == "appraisal"), None)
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
        embed.add_field(name="✨ Chỉ số cộng thêm", value="Không có chỉ số cộng thêm.", inline=False)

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


@tree.command(name="market_browse", description="Xem các vật phẩm hoặc đồng hành đang được bán.")
@app_commands.describe(
    slot="Lọc theo loại trang bị (vũ khí, giáp, mũ...)",
    name="Tìm theo tên vật phẩm hoặc đồng hành"
)
async def market_browse(interaction: discord.Interaction, slot: str = None, name: str = None):
    market = load_market()
    filtered = []

    name = name.lower() if name else None

    for entry in market:
        item = entry["item"]
        item_id = item.get("item_id")
        item_name = item.get("name", item_id or "Không tên")
        info = EQUIPMENT_LIBRARY.get(item_id, {}) if item.get("type") == "equip" else {}

        # Lọc theo slot nếu có
        if slot and item.get("type") == "equip" and info.get("slot") != slot:
            continue

        # Lọc theo tên nếu có
        if name and name not in item_name.lower():
            continue

        filtered.append(entry)

    if not filtered:
        await interaction.response.send_message("❌ Không có vật phẩm phù hợp đang được bán.", ephemeral=True)
        return

    embed = discord.Embed(title="🛒 Chợ Giao Dịch", color=0xFFD700)
    for i, entry in enumerate(filtered[:10]):  # Giới hạn 10 dòng
        item = entry["item"]
        seller = entry["seller_id"]
        price = entry["price"]
        item_name = item.get("name", item.get("item_id", "Không tên"))
        item_type = item.get("type")
        listing_id = entry.get("id", "???")

        if item_type == "equip":
            rarity = item.get("rarity", "unknown").capitalize()
            bonus_str = ""
            if item.get("identify_count", 0):
                bonus = item.get("bonus", {})
                bonus_parts = [f"{k.upper()}: +{v}" for k, v in bonus.items() if v != 0]
                bonus_str = "\n🔧 " + ", ".join(bonus_parts) if bonus_parts else ""
            embed.add_field(
                name=f"{i+1}. {item_name} (Trang bị - {rarity}) (ID: `{listing_id}`)",
                value=f"👤 Người bán: <@{seller}> — 💎 {price} ngọc{bonus_str}",
                inline=False
            )

        elif item_type == "companion":
            rarity = item.get("rarity", "unknown").capitalize()
            level = item.get("level", 1)
            talent = item.get("talent", "?")
            embed.add_field(
                name=f"{i+1}. {item_name} (Đồng hành - {RARITY_COLORS.get(rarity, 'common')}) (Lv.{level})  (ID: `{listing_id}`)",
                value=f"👤 Người bán: <@{seller}> — 💎 {price} ngọc\n📊 Cấp: {level} | 🎖️ Talent: {talent}",
                inline=False
            )

        else:
            # Vật phẩm khác cũng bán bằng ngọc, không còn vàng
            embed.add_field(
                name=f"{i+1}. {item_name} (ID: `{listing_id}`)",
                value=f"👤 Người bán: <@{seller}> — 💎 {price} ngọc",
                inline=False
            )

    await interaction.response.send_message(embed=embed, ephemeral=True)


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

    await interaction.response.send_message(embed=embed)

class ConfirmReleaseView(discord.ui.View):
    def __init__(self, player_id, companion,comp_name, timeout=20):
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

        # Tìm đồng hành cần xóa theo ID duy nhất hoặc tên
        companion_list = player.get("companions", [])
        for i, comp in enumerate(companion_list):
            if comp == self.target_companion:
                del companion_list[i]
                break
        else:
            await interaction.response.send_message("❌ Không tìm thấy đồng hành để giải phóng.", ephemeral=True)
            return

        save_players()
        await interaction.response.edit_message(content=f"🦋 Bạn đã giải phóng đồng hành **{self.target_companion['name']}** thành công.", view=None)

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
    companion = get_companion_by_index(player, index)

    if not companion:
        await interaction.response.send_message(f"❌ Không tìm thấy đồng hành số **{index}**.", ephemeral=True)
        return

    embed = create_companion_embed(companion)
    view = CombinedCompanionView(user_id, index, companion["name"], companion)
    await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

class BattleCompanionView(discord.ui.View):
    def __init__(self, player_id, companion, timeout=60):
        super().__init__(timeout=timeout)
        self.player_id = player_id
        self.companion = companion

        self.add_item(self.RetrieveButton())
        self.add_item(self.PassiveSkillButton())
        self.add_item(self.TrainButton())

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


    class ActiveSkillButton(discord.ui.Button):
        def __init__(self):
            super().__init__(label="🗡️ Xem kỹ năng chủ động", style=discord.ButtonStyle.success)

        async def callback(self, interaction: discord.Interaction):
            view: BattleCompanionView = self.view
            embed = create_offensive_skill_embed(view.companion)
            await interaction.response.send_message(embed=embed, ephemeral=True)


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

class RemoveOneActiveSkillSelect(discord.ui.Select):
    def __init__(self, player_id, companion):
        self.player_id = player_id
        self.companion = companion

        all_skills = load_companion_skills()  # Trả về dict {id: {...}}
        with open("companionskills.json", "r", encoding="utf-8") as f:
            json_skills = json.load(f)
        all_skills.update(json_skills)

        unique_id = companion.get("unique_skill_id")
        options = []

        for skill_id in companion.get("offensives", []):
            if skill_id == unique_id:
                continue  # Không cho gỡ skill đặc trưng

            skill_id = skill_id.get("id") if isinstance(skill_id, dict) else skill_id
            skill = all_skills.get(skill_id)

            if not skill:
                continue

            options.append(discord.SelectOption(
                label=skill.get("name", skill_id),
                value=skill_id,
                description=skill.get("desc", "")[:80]
            ))
        if not options:
            # Không gọi super().__init__ nếu không có option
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
        if selected_id in self.companion.get("offensives", []):
            self.companion["offensives"].remove(selected_id)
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



@tree.command(name="companion_battle", description="Chọn đồng hành ra trận cùng bạn.")
@app_commands.describe(index="Số thứ tự của đồng hành bạn muốn ra trận")
async def companion_battle(interaction: discord.Interaction, index: int):
    user_id = str(interaction.user.id)
    load_players()

    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    player = players[user_id]
    companions = player.get("companions", [])
    if index < 0 or index >= len(companions):
        await interaction.response.send_message("❌ Không tìm thấy đồng hành với số thứ tự đó.", ephemeral=True)
        return

    companion = companions[index]

    # Kiểm tra cấp độ đồng hành
    player_level = player.get("level", 1)
    companion_level = companion.get("level", 1)
    if companion_level >= player_level:
        await interaction.response.send_message(
            f"⚠️ Đồng hành **{companion['name']}** có cấp độ {companion_level} >= cấp độ của bạn ({player_level}). Không thể ra trận.",
            ephemeral=True
        )
        return

    # Hợp lệ -> chuyển sang battle
    companions.pop(index)

    # Nếu đã có đồng hành đang ra trận -> đưa về danh sách
    if "battle_companion" in player and "data" in player["battle_companion"]:
        old_companion = player["battle_companion"]["data"]
        companions.append(old_companion)

    # Cập nhật đồng hành mới ra trận
    player["battle_companion"] = { "data": companion }

    save_players()

    await interaction.response.send_message(
        f"🛡️ Đồng hành **{companion['name']}** đã được chọn ra trận!",
        ephemeral=True
    )



@tree.command(name="recall_companion", description="Gọi đồng hành đang ra trận trở về.")
async def recall_companion(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    load_players()

    if user_id not in players:
        await interaction.response.send_message("❌ Bạn chưa có nhân vật!", ephemeral=True)
        return

    player = players[user_id]
    battle_comp = player.get("battle_companion", {}).get("data")

    if not battle_comp:
        await interaction.response.send_message("❌ Không có đồng hành nào đang ra trận.", ephemeral=True)
        return

    player.setdefault("companions", []).append(battle_comp)
    del player["battle_companion"]

    save_players()
    await interaction.response.send_message(f"📥 **{battle_comp['name']}** đã được gọi trở về danh sách!", ephemeral=True)

class LearnPassiveSkillView(discord.ui.View):
    def __init__(self, player_id, companion, skill_id, next_level):
        super().__init__(timeout=30)
        self.player_id = player_id
        self.companion = companion
        self.skill_id = skill_id
        self.next_level = next_level

    @discord.ui.button(label="🧠 Học kỹ năng", style=discord.ButtonStyle.green)
    async def learn(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = str(interaction.user.id)
        if user_id != self.player_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        player = players.get(user_id)
        if not player:
            await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
            return

        passives = self.companion.setdefault("passives", [])
        existing = next((s for s in passives if s["id"] == self.skill_id), None)
        current_level = existing["level"] if existing else 0
        next_level = current_level + 1

        # ⚠️ Xác định xem khác class không
        skill_class = companion_passives[self.skill_id].get("class")
        companion_class = self.companion.get("class")
        multiplier = 2 if skill_class and skill_class != companion_class else 1

        # Tính chi phí theo cấp
        gold_cost = 0
        gem_cost = 0
        if next_level <= 10:
            gold_cost = next_level * 1000 * multiplier
        elif next_level <= 20:
            gem_cost = (next_level - 10) * multiplier
        else:
            gem_cost = (next_level - 10) * 2 * multiplier

        # Kiểm tra tài nguyên
        if gold_cost > 0 and player.get("gold", 0) < gold_cost:
            await interaction.response.send_message(f"💰 Bạn không đủ vàng! Cần `{gold_cost}`.", ephemeral=True)
            return
        if gem_cost > 0 and player.get("gem", 0) < gem_cost:
            await interaction.response.send_message(f"💎 Bạn không đủ gem! Cần `{gem_cost}`.", ephemeral=True)
            return

        # Trừ tài nguyên
        player["gold"] -= gold_cost
        player["gem"] -= gem_cost

        # Cập nhật level
        if existing:
            existing["level"] = next_level
        else:
            passives.append({ "id": self.skill_id, "level": 1 })

        save_players()

        cost_msg = f"-{gold_cost} vàng" if gold_cost > 0 else f"-{gem_cost} gem"
        await interaction.response.send_message(
            f"✅ Đã học/nâng cấp kỹ năng **{companion_passives[self.skill_id]['name']}** lên Lv {next_level}!\n"
            f"💰 Chi phí: {cost_msg}" +
            (" ⚠️ (Hệ khác nên phí gấp đôi)" if multiplier == 2 else ""),
            ephemeral=True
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
            view = LearnPassiveSkillView(user_id, companion, id, current_level + 1)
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


@tree.command(name="help", description="Xem danh sách lệnh và hướng dẫn chơi")
async def help_command(interaction: discord.Interaction):
    help_text = (
        "📜 **PHONG VÂN TRUYỆN: THỜI ĐẠI MỚI 0.9.0 BETA Hướng Dẫn & Danh Sách Lệnh**\n\n"

        "**🔰 Nhân vật**\n"
        "`/register` – Tạo nhân vật mới\n"
        "`/profile` – Xem thông tin nhân vật\n"
        "`/addpoints` – Phân điểm thuộc tính\n"
        "`/inventory` – Xem kho đồ\n"
        "`/chooseclass` – Chuyển nghề\n"

        "**⚔️ Chiến đấu**\n"
        "`/duel` – Thách đấu người chơi khác\n"
        "`/boss` – Chiến boss (nếu có boss xuất hiện)\n"
        "`/skill` – Dùng kỹ năng trong trận đấu\n"
        "`/useitem` – Dùng vật phẩm trong chiến đấu\n"
        "`/challenge` – Tháp thử thách\n"
        "`/hero_challenge` – Khiêu chiến anh hùng\n"
        "`/wanted` – Bảng truy nã\n"

        "**🎒 Vật phẩm & Trang bị**\n"
        "`/equip` – Trang bị một món đồ\n"
        "`/unequip` – Tháo trang bị\n"
        "`/equipment` – Xem trang bị đang mặc\n"
        "`/inspect` – Xem thông tin vật phẩm trong kho\n"
        "`/identify` – Giám định trang bị (cần cuộn giám định)\n"
        "`/dismantle` – Phân giải trang bị thành vàng\n"

        "**📘 Kỹ năng**\n"
        "`/learn` – Học kỹ năng mới\n"
        "`/skills` – Xem kỹ năng đã học & đang trang bị\n"
        "`/equip_skill` – Trang bị kỹ năng\n"
        "`/unequip_skill` – Gỡ kỹ năng\n"
        "`/passives_list` – Xem các kỹ năng bị động có thể học\n"
        "`/learnpassive` – Học kỹ năng bị động\n"
        "`/passives` – Danh sách kỹ năng bị động đã học\n"

        "**🧬 Đồng hành**\n"
        "`/summon` – Triệu hồi đồng hành\n"
        "`/companions` – Xem danh sách toàn bộ đồng hành bạn sở hữu\n"
        "`/companion_info` – Xem thông tin chi tiết của đồng hành theo chỉ số\n"
        "`/companion_battle` – Cử một đồng hành ra trận\n"
        "`/companion_battle_info` – Xem thông tin chi tiết của đồng hành ra trận\n"
        "`/recall_companion` – Gỡ đồng hành khỏi chiến đấu, chuyển về danh sách\n"
        "`/companion_learnable_passives` – Xem kỹ năng bị động mà đồng hành có thể học\n"
        "`/show_offensive_skills` – Xem kỹ năng chủ động đồng hành có thể học\n"
        "`/companion_skill_order ` – Thiết lập thứ tự kĩ năng đồng hành\n"

        "**🏪 Chợ Giao Dịch**\n"
        "`/market_sell` – Đăng bán trang bị chưa bị khóa\n"
        "`/market_browse` – Xem danh sách vật phẩm đang rao bán\n"
        "`/market_buy` – Mua vật phẩm từ chợ\n"

        "**💬 Khác**\n"
        "`/gamble` – Liều thì ăn nhiều\n"
        "`/rank` – Bảng xếp hạng\n"
        "`/help` – Xem hướng dẫn và danh sách lệnh\n"
    )

    await interaction.response.send_message(help_text, ephemeral=True)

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
        "tank": "🛡️ **Đỡ Đòn** – Sinh tồn bền bỉ, khiên và phản đòn, tạo aggro.",
        "pathfinder": "🧭 **Người Dẫn Đường** – Cân bằng, kỹ năng đa dạng, thích nghi nhanh.",
        "oracle": "🔮 **Tiên Tri** – Hỗ trợ, hồi phục, khống chế và kháng phép tốt.",
        "archer": "🏹 **Xạ Thủ** – Tầm xa, chính xác cao, tốc độ bắn lớn.",
        "wuxia": "🌀 **Hiệp Khách** – Phong cách kiếm hiệp, nhanh nhẹn, chém liên hoàn.",
        "xianxia": "☯️ **Tu Chân** – Tâm pháp nội lực, công phép, cảm nhận mạnh.",
        "jiangwu": "🐉 **Võ Tướng** – Cường công thương, vượt lên tuyến đầu, sát thương vật lý + phản công mạnh.",
        "dancer": "💃 **Vũ Công** – Linh hoạt, né tránh cao, tấn công nhanh, tăng cơ hội tránh đòn.",
        "hunter": "🎯 **Thợ Săn** – Kỹ năng vũ khí tầm xa, thích ứng linh hoạt, kiểm soát chiến trường."
    }



    for key, desc in classes.items():
        embed.add_field(name=key.upper(), value=desc, inline=False)

    embed.set_footer(text="Dùng /chooseclass để chuyển class.")
    await interaction.response.send_message(embed=embed, ephemeral=True)

CHALLENGE_COSTS = {
    "easy": {"gold": 20000, "gem": 10},
    "hard": {"gold": 80000, "gem": 50}
}

class HeroChallengeView(View):
    def __init__(self, uid):
        super().__init__(timeout=60)
        self.uid = uid
        # Bỏ self.add_item(...)

    @discord.ui.button(label="🟢 Khiêu Chiến (Dễ)", style=discord.ButtonStyle.green, custom_id="challenge_easy")
    async def challenge_easy(self, interaction: Interaction, button: Button):
        await handle_challenge_click(interaction, difficulty="easy")

    @discord.ui.button(label="🔴 Khiêu Chiến (Khó)", style=discord.ButtonStyle.danger, custom_id="challenge_hard")
    async def challenge_hard(self, interaction: Interaction, button: Button):
        await handle_challenge_click(interaction, difficulty="hard")

    @discord.ui.button(label="🛍️ Đổi Quà", style=discord.ButtonStyle.secondary, custom_id="challenge_shop")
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

    # Gọi hàm bắt đầu trận đấu đầu tiên
    await start_hero_battle(interaction, player)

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
                # Không return, chờ xử lý trong handle_turn_based_skill_use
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
        await asyncio.sleep(0.5)

async def handle_turn_based_skill_use(interaction, player, hero, slot):
    """Xử lý lượt người chơi chọn kỹ năng"""
    await interaction.response.defer()
    challenge = player.get("challenge_state")
    if not challenge:
        await interaction.followup.send("❗ Khiêu chiến đã kết thúc hoặc chưa bắt đầu.", ephemeral=True)
        return

    skills = player.get("equipped_skills", [None] * 4)
    skill_id = skills[slot - 1]
    if not skill_id:
        await interaction.followup.send("❗ Slot kỹ năng trống.", ephemeral=True)
        return

    skill = skills_data.get(skill_id)
    if not skill:
        await interaction.followup.send("❗ Kỹ năng **{skill_id}** không tồn tại.", ephemeral=True)
        return

    companion = player.get("battle_companion", {}).get("data")
    stats = calculate_attributes(player)

    # Gọi process_turn với slot được chọn
    msg = await process_turn(interaction, player, hero, companion, is_player=True, slot=slot)
    await interaction.followup.send(msg, ephemeral=True)

    if hero["hp"] <= 0:
        await handle_victory(interaction, player, hero)
        return
    if player["hp"] <= 0:
        await interaction.followup.send(f"💀 **{player['name']}** đã bị hạ gục!", ephemeral=True)
        player["challenge_state"]["active"] = False
        return

    # Tiếp tục vòng lặp chiến đấu
    await process_battle_turns(interaction, player, companion, hero)

# Biến toàn cục (load một lần khi khởi động bot)
with open("companions.json", "r", encoding="utf-8") as f:
    companion_catalog = json.load(f)

async def process_turn(interaction, attacker, target, owner=None, is_player=False, slot=None):
    """Xử lý lượt tấn công của một thực thể (player hoặc companion)"""
    if not attacker or not target:
        return "⚠️ Thực thể không hợp lệ!"
    # Kiểm tra stats
    stats = attacker.get("stats")
    if not stats:
        print(f"Warning: Attacker {attacker.get('name', 'Unknown')} has no stats")
        return f"⚠️ Lỗi: Không tìm thấy chỉ số cho **{attacker.get('name', 'Unknown')}**!"

    # Kiểm tra HP
    if attacker.get("hp", 0) <= 0:
        return f"💀 **{attacker.get('name', 'Unknown')}** đã bị hạ gục!"
    if target.get("hp", 0) <= 0:
        return f"⚰️ **{target.get('name', 'Unknown')}** đã bị tiêu diệt!"
    skills = []
    # Tính toán stats cho target
    if target["class"] in ["Striker", "Sage", "Guardian", "Sensate"]:
        skills = attacker.get("offensives", [])
        target_stats = calculate_companion_full_stats(target, owner)
    else:
        skills = attacker.get("equipped_skills", [])
        target_stats = calculate_attributes(target)
    # Lấy kỹ năng (cho companion hoặc player)
    chosen_skill = None
    if not skills:
        msg = f"🗡️ **{attacker['name']}** tấn công thường:\n"
        base_dmg = stats["phys_atk"]
        reduction = calculate_damage_reduction(target_stats["phys_def"], stats.get("phys_pen", 0))
    else:
        if is_player and slot is not None:
            # Người chơi chọn kỹ năng cụ thể qua slot
            skill_id = skills[slot - 1]
            skill_data = skills_data.get(skill_id)
            if not skill_data:
                print(f"Warning: Skill {skill_id} not found in skills_data for {attacker.get('name')}")
                return f"❗ Kỹ năng **{skill_id}** không tồn tại!"
            if skill_data.get("type") == "magic" and attacker.get("mana", 0) < skill_data.get("mana_cost", 0):
                return f"❗ Không đủ mana để sử dụng **{skill_data['name']}**!"
            if skill_data.get("type") == "phys" and attacker.get("stamina", 0) < skill_data.get("stamina_cost", 0):
                return f"❗ Không đủ stamina để sử dụng **{skill_data['name']}**!"
            if skill_data.get("type") == "support" and attacker.get("mana", 0) < skill_data.get("mana_cost", 0):
                return f"❗ Không đủ mana để sử dụng **{skill_data['name']}**!"
            chosen_skill = skill_data
        else:
            # Logic cho companion hoặc khi không có slot (tự động chọn kỹ năng)
            skill_index = attacker.get("skill_index", 0)
            for offset in range(len(skills)):
                i = (skill_index + offset) % len(skills)
                skill = skills[i]
                skill_id = skill.get("id") if isinstance(skill, dict) else skill
                skill_data = skills_data.get(skill_id)
                if not skill_data:
                    print(f"Warning: Skill {skill_id} not found in skills_data for {attacker.get('name')}")
                    continue
                if skill_data.get("type") == "magic" and attacker.get("mana", 0) < skill_data.get("mana_cost", 0):
                    continue
                if skill_data.get("type") == "phys" and attacker.get("stamina", 0) < skill_data.get("stamina_cost", 0):
                    continue
                chosen_skill = skill_data
                attacker["skill_index"] = (i + 1) % len(skills)
                break

        if not chosen_skill:
            msg = f"🗡️ **{attacker['name']}** tấn công thường:\n"
            base_dmg = stats["phys_atk"]
            reduction = calculate_damage_reduction(target_stats["phys_def"], stats.get("phys_pen", 0))
        else:
            msg = f"🗡️ **{attacker['name']}** dùng **{chosen_skill['name']}**:\n"
            if chosen_skill["type"] == "support":
                # Xử lý kỹ năng support (buff, debuff, hồi phục, v.v.)
                attacker["mana"] = attacker.get("mana", 0) - chosen_skill.get("mana_cost", 0)
                attacker["stamina"] = attacker.get("stamina", 0) - chosen_skill.get("stamina_cost", 0)
                base_dmg = 0  # Không gây sát thương
                reduction = 0
                if "heal" in chosen_skill:
                    heal_amount = chosen_skill.get("heal_amount", 0)
                    attacker["hp"] = min(stats["max_hp"], attacker.get("hp", 0) + heal_amount)
                    msg += f"❤️ Hồi phục {heal_amount} HP\n"
            else:
                # Kỹ năng phys hoặc magic
                if "scale" not in chosen_skill:
                    chosen_skill["scale"] = 1.0
                if chosen_skill["type"] == "magic":
                    attacker["mana"] = attacker.get("mana", 0) - chosen_skill.get("mana_cost", 0)
                    base_dmg = stats["magic_atk"] * chosen_skill["scale"]
                    reduction = calculate_damage_reduction(target_stats["magic_def"], stats.get("magic_pen", 0))
                else:
                    attacker["stamina"] = attacker.get("stamina", 0) - chosen_skill.get("stamina_cost", 0)
                    base_dmg = stats["phys_atk"] * chosen_skill["scale"]
                    reduction = calculate_damage_reduction(target_stats["phys_def"], stats.get("phys_pen", 0))
            if "support" in chosen_skill:
                for buff in chosen_skill["support"]:
                    attacker.setdefault("active_buffs", []).append({
                        "stat": buff["stat"],
                        "amount": buff["amount"],
                        "is_percent": buff.get("is_percent", False),
                        "duration": buff.get("duration", 2)
                    })
                    msg += f"🛡️ Áp dụng buff: {EFFECT_LABELS_VI.get(buff['stat'])} +{buff['amount']} ({buff['duration']} lượt)\n"

    attack_count = int(stats.get("attack_count", 1))  # Đảm bảo số nguyên
    if isinstance(stats.get("attack_count"), float):
        attack_count = int(round(stats.get("attack_count")))

    total_dmg = 0
    crit_count = 0
    hit_count = 0
    for _ in range(attack_count):
        if random.random() >= stats.get("accuracy", 100) / (stats.get("accuracy", 100) + target_stats.get("evasion", 0)):
            continue
        hit_count += 1
        hit_dmg = base_dmg
        if random.random() < stats.get("crit_rate", 0) / 100:
            hit_dmg *= stats.get("crit_dmg", 1.5)
            crit_count += 1
        total_dmg += int(hit_dmg * (1 - reduction))

    # Xử lý khiên phép
    barrier = target_stats.get("magic_barrier", 0)
    if barrier > 0:
        if total_dmg <= barrier:
            target_stats["magic_barrier"] -= total_dmg
            msg += f"🛡️ Khiên phép hấp thụ hết ({target_stats['magic_barrier']} còn)\n"
            total_dmg = 0
        else:
            target_stats["magic_barrier"] = 0
            total_dmg -= barrier
            msg += "🛡️ Khiên phép bị phá!\n"

        # Cập nhật HP và ghi nhận sát thương
    total_dmg /= 3
    if target["hp"] > total_dmg:
        total_dmg = min(target["hp"], total_dmg)  
    target["hp"] -= total_dmg  
    msg += f"🗡️Tấn công {target['name']} {total_dmg} sát thương!\n"

    if chosen_skill and "debuff" in chosen_skill:
        for debuff in chosen_skill["debuff"]:
            if random.random() < target_stats.get("effect_res", 0) / 100:
                msg += f"🛡️ Kháng **{EFFECT_LABELS_VI.get(debuff['stat'], debuff['stat'])}**\n"
                continue
            target.setdefault("active_buffs", []).append({
                "stat": debuff["stat"],
                "amount": debuff["amount"],
                "is_percent": debuff.get("is_percent", False),
                "duration": debuff.get("duration", 2)
            })
            msg += f"🧪 Áp dụng debuff: {EFFECT_LABELS_VI.get(debuff['stat'])} {debuff['amount']} ({debuff['duration']} lượt)\n"

    # Xử lý lifesteal và manasteal
    lifesteal = int(total_dmg * stats.get("lifesteal_percent", 0) / 100)
    manasteal = int(total_dmg * stats.get("manasteal_percent", 0) / 100)
    if lifesteal > 100:
        msg += f"❤️ Hút {lifesteal} HP\n"
        attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + lifesteal)
    if manasteal > 100:
        msg += f"💠 Hút {manasteal} mana\n"
        attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + manasteal)

    # Cập nhật tài nguyên
    attacker["mana"] = min(stats["mana"], attacker.get("mana", stats["mana"]) + stats["mana_regen"])
    attacker["stamina"] = min(stats["stamina"], attacker.get("stamina", stats["stamina"]) + 50 + stats["stamina_regen"])
    attacker["hp"] = min(stats["max_hp"], attacker.get("hp", stats["max_hp"]) + stats.get("hp_regen", 0))
    return msg

async def companion_attack(companion, boss, owner):
    """Xử lý lượt tấn công của đồng hành"""
    if not companion or companion.get("hp", 0) <= 0:
        return f"💀 Đồng hành **{companion.get('name', 'Unknown')}** đã bị hạ gục!"
    
    # Tính toán stats cho companion
    companion_stats = calculate_companion_full_stats(companion, owner)
    companion_with_stats = companion.copy()  # Sao chép companion để không sửa dữ liệu gốc
    companion_with_stats["stats"] = companion_stats  # Thêm stats vào companion
    
    return await process_turn(None, attacker=companion_with_stats, target=boss, owner=owner, is_player=False)

async def hero_turn(interaction, hero, player, companion):
    """Xử lý lượt của hero"""
    if hero["hp"] <= 0:
        return f"💀 **{hero['name']}** đã bị hạ gục!"
    
    # Chọn mục tiêu dựa trên aggro
    target = select_target_by_aggro(player, companion)
    if not target:
        return f"❗ Không có mục tiêu để tấn công!"
    
    return await process_turn(interaction, attacker=hero, target=target, is_player=False)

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
    def __init__(self, player, hero):
        super().__init__(timeout=60)
        self.player = player
        self.hero = hero
        self.skill_buttons = []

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
            await handle_turn_based_skill_use(interaction, self.player, self.hero, slot)
        return callback

    @discord.ui.button(label="❌ Bỏ cuộc", style=discord.ButtonStyle.danger, row=1)
    async def surrender(self, interaction: discord.Interaction, button: Button):
        await interaction.response.send_message("💀 Bạn đã bỏ cuộc khỏi khiêu chiến anh hùng.", ephemeral=True)
        self.player["challenge_state"]["active"] = False
        self.stop()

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
        await interaction.followup.send(msg)
        return
    if is_player_turn:
        embed = discord.Embed(
            title=f"Lượt của {player['name']}",
            description="🧠 Hãy chọn một kỹ năng để tấn công!",
            color=discord.Color.blue()
        )
        await interaction.followup.send(embed=embed, view=SkillSelectView(player, hero), ephemeral=True)
    else:
        await interaction.followup.send(msg, ephemeral=True)
        await hero_turn(interaction, hero, player)
    challenge = player.get("challenge_state")
    if challenge:
        embed.set_footer(text=f"Ải hiện tại: {challenge['win_count'] + 1} / 5")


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

                    embed = discord.Embed(
                        title="💨 Boss đã bỏ trốn!",
                        description=f"**{boss_active['name']}** đã rút lui vì không bị tiêu diệt sau 2 phút...",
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
                    embed = discord.Embed(
                        title="💨 Ultimate Boss biến mất!",
                        description=f"**{ultimate_boss_active['name']}** đã biến mất sau 10 phút!",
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
