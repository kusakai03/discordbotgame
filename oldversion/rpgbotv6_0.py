import discord
from discord import ui
from discord.ui import View, Button
from discord import app_commands
from discord.ext import tasks
import asyncio, random, json, os
from rpgbotbattletower import create_battle_tower_boss, get_challenge_leaderboard
from rpgbotcompanion import calculate_companion_full_stats, companion_attack, create_companion_embed, create_offensive_skill_embed, create_passive_skill_embed, generate_random_companion, get_battle_companion, get_companion_by_index, is_offensive_skill, load_comp_passive_skills, load_companion_skills
from rpgbotequipment import RARITY_COLORS_RGB, RARITY_COLORS, calculate_attributes, get_main_attributes_text,give_item,dismantle_equipment,calculate_boss_attributes_full, apply_equipment_stats,generate_equipment_from_catalog, identify_equipment, format_equipment, get_random_loot_for_boss
from discord import ButtonStyle

intents = discord.Intents.default()
intents.message_content = True
bot = discord.Client(intents=intents)
tree = app_commands.CommandTree(bot)

players = {}
battles = {}
boss_active = None
ultimate_boss_active = None 

# Load skills from JSON
SKILL_FILE = "skills.json"
if os.path.exists(SKILL_FILE):
    with open(SKILL_FILE, "r", encoding="utf-8") as f:
        skills_data = json.load(f)
else:
    skills_data = {}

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
    if "active_buffs" not in p or not p["active_buffs"]:
        return

    new_buffs = []
    for buff in p["active_buffs"]:
        buff["duration"] -= 1
        if buff["duration"] > 0:
            new_buffs.append(buff)

    p["active_buffs"] = new_buffs


async def handle_skill_use(interaction, slot, player, boss=None, boss_type="normal", target_user=None):
    uid = str(interaction.user.id)
    show = "battle_tower" in boss if boss else False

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

            else:
                buff_data = {
                    "stat": stat,
                    "amount": amt,
                    "is_percent": is_percent,
                    "duration": duration
                }

                target_player["active_buffs"].append(buff_data.copy())
                msg += f"\n🛡️ Buff {stat} +{amt}{'%' if is_percent else ''} ({duration} lượt) cho {target_player['name']}."

                # Nếu target có companion, buff cho companion luôn
                companion_info = target_player.get("battle_companion")
                if companion_info:
                    companion = companion_info.get("data")
                    if companion and companion.get("hp", calculate_companion_full_stats(companion)["max_hp"]) > 0:
                        companion.setdefault("active_buffs", []).append(buff_data.copy())
                        msg += f"\n🤝 Companion **{companion.get('name', '???')}** của {target_player['name']} cũng được buff!"

        if boss and uid in boss.get("hp_by", {}) and boss["hp_by"][uid] > 0:
            msg += boss_counter_attack(uid, boss)

        # Hồi stamina và giảm buff như phần tấn công
        player["stamina"] = min(base_stats["stamina"], player.get("stamina", base_stats["stamina"]) + 50)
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

    if not boss or uid in boss.get("hp_by", {}) and boss["hp_by"][uid] <= 0:
        await interaction.response.send_message("❗ Không có boss hoặc bạn đã bị hạ.", ephemeral=show)
        return

    boss_stats = calculate_boss_attributes_full(boss)

    # Né đòn
    hit_chance = stats.get("accuracy", 100) / (stats.get("accuracy", 100) + boss_stats.get("evasion", 0))
    if random.random() > hit_chance:
        msg += f"😵 Boss **{boss['name']}** đã né đòn!"
        msg += boss_counter_attack(uid, boss)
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
            effect_res = stats.get("effect_res", 1)
            chance = effect_res / 100
            if random.random() < chance:
                msg += f"\n🛡️ Boss **{boss['name']}** đã kháng hiệu ứng **{debuff['stat']}**!"
                continue  # Bỏ qua debuff này

            boss["active_buffs"].append({
                "stat": debuff["stat"],
                "amount": debuff["amount"],
                "is_percent": debuff.get("is_percent", False),
                "duration": debuff.get("duration", 1)
            })
            msg += f"\n🧪 Boss bị giảm {debuff['stat']} {debuff['amount']} ({debuff['duration']} lượt)"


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
                if is_percent:
                    hp_loss = int(boss_stats["max_hp"] * amt / 100)
                else:
                    hp_loss = int(amt)
                total_hp_loss += hp_loss
        print(total_hp_loss)
        # Trừ HP nếu có
        if total_hp_loss < 0:
            boss["current_hp"] += total_hp_loss
            msg += f"\n☠️ Boss **{boss['name']}** mất {total_hp_loss} HP từ hiệu ứng debuff!"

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
    # Hồi stamina và giảm buff
    player["stamina"] = min(base_stats["stamina"], player.get("stamina", base_stats["stamina"]) + 50)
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
            return f"\n🌀 Boss cố gắng tấn công **{victim_data['name']}** nhưng bị né tránh!"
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
                msg += f"\n💢 **{victim_data['name']}** bị ảnh hưởng bởi hiệu ứng `{debuff['stat']}` trong {debuff.get('duration', 2)} lượt!"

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
                msg += f"\n🔁 **{victim_data['name']}** phản kích lại Boss gây {counter_dmg} sát thương!"
                if absorbable > 0:
                    msg += f" (khiên phép boss chặn {absorbable}, tiêu hao {absorbable} mana)"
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
                msg += f"\n💢 Đồng hành **{comp['name']}** bị ảnh hưởng bởi hiệu ứng `{debuff['stat']}` trong {debuff.get('duration', 2)} lượt!"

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
        msg += f"\n✨ Boss được cường hóa `{buff['stat']} +{buff['amount']}` trong {buff.get('duration', 3)} lượt!"

    return msg

def handle_boss_defeated(boss_obj, boss_type):
    global boss_active, ultimate_boss_active, players

    msg = f"\n🏆 Boss **{boss_obj['name']}** đã bị tiêu diệt!"
    killer = boss_obj.get("last_hit_by")
    if killer and killer in players:
        msg += f"\n💥 **{players[killer]['name']}** là người kết liễu!"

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

        level_up_msg = ""

        if boss_obj.get("battle_tower"):
            current_floor = boss_obj.get("floor")
            
            # Luôn tăng challenge_level lên tầng tiếp theo sau khi thắng
            p["challenge_level"] = current_floor + 1
            msg += f"\n📈 **{p['name']}** đã tiến lên **Tầng {p['challenge_level']}** của Battle Tower!"

            # Cập nhật highest nếu cần
            if p["challenge_level"] > p.get("highest_challenge_level", 1):
                p["highest_challenge_level"] = p["challenge_level"]

            # Nếu đánh tầng cũ (tức là không phải tầng cao nhất mình từng đến) → không thưởng
            if current_floor < p["highest_challenge_level"] - 1:
                gain_xp = gain_gold = 0
                msg += f"\n⚠️ **{p['name']}** đang đánh tầng cũ (**{current_floor} < {p['highest_challenge_level'] - 1}**) nên không nhận XP/vàng."

            # Xoá boss nếu cần
            if "battle_tower_boss" in p:
                del p["battle_tower_boss"]


        # Sau khi xử lý, mới cộng XP/vàng
        if gain_xp > 0:
            p["xp"] += gain_xp
        if gain_gold > 0:
            p["gold"] += gain_gold

        while p["xp"] >= calculate_attributes(p)["xp_required"]:
            p["xp"] -= calculate_attributes(p)["xp_required"]
            p["level"] += 1
            p["unspent_points"] = p.get("unspent_points", 0) + 3
            level_up_msg += f"\n⬆️ **{p['name']}** đã lên cấp {p['level']}!"

        if gain_xp > 0 or gain_gold > 0:
            msg += f"\n🎉 **{p['name']}** nhận {gain_xp} XP và {gain_gold} vàng!{level_up_msg}"

        # 🎓 Đồng hành cũng nhận XP
        companion_info = p.get("battle_companion")
        if companion_info:
            comp = companion_info["data"]
            comp["xp"] = comp.get("xp", 0) + gain_xp
            comp_level_up_msg = ""
            while comp["xp"] >= xp_required(comp.get("level", 1)):
                comp["xp"] -= xp_required(comp.get("level", 1))
                comp["level"] = comp.get("level", 1) + 1
                calculate_companion_full_stats(comp)
                comp_level_up_msg += f"\n✨ Đồng hành **{comp['name']}** đã lên cấp {comp['level']}!"
            msg += f"\n🎓 Đồng hành **{comp['name']}** nhận {gain_xp} XP!{comp_level_up_msg}"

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

def xp_required(level):
    return 100 + (level - 1) * 242

def create_player(user: discord.User):
    stats = {
        "name": user.display_name,
        "str": 5,
        "dex": 5,
        "int": 5,
        "vit": 5,
        "lck": 5,
        "level": 1,
        "xp": 0,
        "gold": 0,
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
@app_commands.describe(class_name="Tên class muốn chọn (mage, warrior, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia)")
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
        "xianxia": "sen"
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
        "xianxia": "staff"
    }

    if class_name not in valid_classes:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: mage, warrior, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia", ephemeral=True)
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
    if item.get("type") != "equip" or not item.get("identify_count", 0):
        await interaction.response.send_message("❗ Vật phẩm này không thể trang bị (chưa giám định?).", ephemeral=True)
        return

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
    await interaction.response.send_message(msg)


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


@tree.command(name="passives_list", description="Xem danh sách kỹ năng bị động theo class")
@app_commands.describe(class_name="Tên class (warrior, mage, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia)")
async def passives_list(interaction: discord.Interaction, class_name: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    class_name = class_name.lower()
    if class_name not in ["warrior", "mage", "rogue", "tank", "pathfinder", "oracle", "archer", "wuxia", "xianxia"]:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: warrior, mage, rogue, tank, pathfinder, oracle, archer, wuxia, xianxia", ephemeral=True)
        return

    p = players[uid]
    learned = p.get("passive_skills", {})

    msg = f"📘 **Kỹ năng bị động của class `{class_name}`:**\n"
    found = False

    for key, skill in passive_skills.items():
        if skill.get("class") != class_name:
            continue
        found = True
        level = learned.get(key, 0)
        max_level = skill.get("max_level", 10)
        msg += f"🔹  **{skill['name']}** (`{key}`) (Lv {level}/{max_level})\n"

    if not found:
        msg += "⚠️ Không có kỹ năng nào được định nghĩa cho class này."

    await interaction.response.send_message(msg, ephemeral=True)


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

    embed = discord.Embed(
        title=f"📘 Danh sách kỹ năng{' - ' + type.upper() if type else ''}",
        description="Bạn có thể học những kỹ năng dưới đây:",
        color=0x00BFFF
    )

    count = 0
    for key, s in skills_data.items():
        if type and s["type"] != type:
            continue

        price = s.get("price", 50)
        weapon_type = s.get("weapon_type", "any")
        weapon_text = "mọi loại vũ khí" if weapon_type == "any" else f"vũ khí loại `{weapon_type}`"
        desc = f"💰 {price} vàng — Dùng với {weapon_text}"

        embed.add_field(name=f"{s['name']} (`{key}`)", value=desc, inline=False)
        count += 1

        if count >= 25:
            break  # Discord giới hạn 25 field/1 embed

    if count == 0:
        embed.description += "\n❗ Không có kỹ năng nào thuộc loại này."

    await interaction.response.send_message(embed=embed)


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

    p = players[uid]
    owned_skills = p.get("owned_skills", [])
    data = skills_data[skill]
    name = data["name"]
    desc = data["desc"]
    price = data.get("price", 100)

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
        "xianxia": "Tu chân"
    }.get(p.get("class", "unemployed"), "Không rõ")

    stats = f"🔰 **{p['name']}** - Cấp {p.get('level', 1)}\n"
    stats += f"🎯 Nghề nghiệp: {class_vi}\n"
    stats += f"⭐ XP: {p.get('xp', 0)} / {attr['xp_required']} | 💰 Vàng: {p.get('gold', 0)}\n"
    stats += f"📌 Điểm thuộc tính chưa dùng: {p.get('unspent_points', 0)}\n"
    # Tính tổng bonus từ trang bị đã giám định
    total_bonus = {"str": 0, "dex": 0, "vit": 0, "int": 0, "lck": 0, "sen": 0}
    # ➕ Cộng thêm bonus từ kỹ năng bị động
    for skill_id, level in p.get("passive_skills", {}).items():
        skill = passive_skills.get(skill_id)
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
    f"❤️‍🩹 Hút HP: {int(attr.get('lifesteal_percent', 0))}%\n"
    f"🔋 Hút MP: {int(attr.get('manasteal_percent', 0))}%\n")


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
    uid = str(interaction.user.id)
    tid = str(target.id)

    if uid == tid:
        await interaction.response.send_message("❗ Không thể đấu với chính mình.", ephemeral=True)
        return
    if uid not in players or tid not in players:
        await interaction.response.send_message("❗ Cả hai người phải có nhân vật.", ephemeral=True)
        return
    if any(uid in b["players"] or tid in b["players"] for b in battles.values()):
        await interaction.response.send_message("❗ Một trong hai đang trong trận đấu.", ephemeral=True)
        return

    class ConfirmView(View):
        def __init__(self):
            super().__init__(timeout=30)
            self.value = None

        @discord.ui.button(label="Chấp nhận", style=discord.ButtonStyle.success)
        async def accept(self, interaction_button: discord.Interaction, button: Button):
            if interaction_button.user.id != target.id:
                await interaction_button.response.send_message("❌ Bạn không phải người được thách đấu!", ephemeral=True)
                return
            self.value = True
            self.stop()

        @discord.ui.button(label="Từ chối", style=discord.ButtonStyle.danger)
        async def decline(self, interaction_button: discord.Interaction, button: Button):
            if interaction_button.user.id != target.id:
                await interaction_button.response.send_message("❌ Bạn không phải người được thách đấu!", ephemeral=True)
                return
            self.value = False
            self.stop()

    view = ConfirmView()
    await interaction.response.send_message(f"🤺 {target.mention}, bạn có chấp nhận lời thách đấu từ **{players[uid]['name']}** không?", view=view)
    await view.wait()

    if view.value is None:
        await interaction.edit_original_response(content="⌛ Hết thời gian phản hồi. Trận đấu bị hủy.", view=None)
        return

    if view.value is False:
        await interaction.edit_original_response(content="❌ Lời thách đấu đã bị từ chối.", view=None)
        return

    # Bắt đầu trận đấu
    # Tính toán thuộc tính
    player1 = players[uid]
    player2 = players[tid]
    stats1 = calculate_attributes(player1)
    stats2 = calculate_attributes(player2)

    # Lấy đồng hành (nếu có)
    comp1 = player1.get("battle_companion", {}).get("data")
    comp2 = player2.get("battle_companion", {}).get("data")
    stats1c = calculate_companion_full_stats(comp1) if comp1 else None
    stats2c = calculate_companion_full_stats(comp2) if comp2 else None

    # Tạo danh sách thực thể và sắp xếp theo speed
    entities = [(uid, stats1)]
    if comp1: entities.append((uid+"_comp", stats1c))
    entities += [(tid, stats2)]
    if comp2: entities.append((tid+"_comp", stats2c))
    turn_order = sorted(entities, key=lambda x: x[1]["speed"], reverse=True)
    turn_queue = [e[0] for e in turn_order]

    # Khởi tạo dữ liệu trận đấu
    battle_id = f"{uid}_{tid}_{random.randint(1000,9999)}"
    battles[battle_id] = {
        "players": [uid, tid],
        "turn_queue": turn_queue,
        "turn_index": 0,
        "hp": {e[0]: e[1]["max_hp"] for e in entities},
        "mana": {e[0]: e[1]["mana"] for e in entities},
        "barrier": {e[0]: e[1]["magic_barrier"] for e in entities},
        "active_buffs": {e[0]: [] for e in entities},
        "stats": {e[0]: e[1] for e in entities},
        "names": {
            uid: player1["name"],
            tid: player2["name"]
        }
    }
    if comp1: battles[battle_id]["names"][uid+"_comp"] = comp1["name"]
    if comp2: battles[battle_id]["names"][tid+"_comp"] = comp2["name"]


    await interaction.edit_original_response(
        content=f"⚔️ Trận đấu giữa **{players[uid]['name']}** và **{players[tid]['name']}** đã bắt đầu!",
        view=None
    )

async def handle_next_turn(interaction, battle_id):
    battle = battles[battle_id]
    turn_queue = battle["turn_queue"]
    turn_index = battle["turn_index"]

    if turn_index >= len(turn_queue):
        battle["turn_index"] = 0
        turn_index = 0

    entity_id = turn_queue[turn_index]
    name = battle["names"].get(entity_id, "???")

    if entity_id in battle["players"]:
        await prompt_player_action(interaction, battle_id, entity_id)
    else:
        await handle_companion_action(interaction, battle_id, entity_id)

async def prompt_player_action(interaction, battle_id, uid):
    skills = players[uid].get("equipped_skills", [])[:4]

    class SkillView(View):
        def __init__(self):
            super().__init__(timeout=30)

        async def skill_action(self, interaction_button, skill_id):
            await execute_pvp_action(interaction, battle_id, uid, skill_id)

        @discord.ui.button(label="Skill 1", style=ButtonStyle.primary)
        async def skill1(self, interaction_button: discord.Interaction, button: Button):
            await self.skill_action(interaction_button, skills[0])

        @discord.ui.button(label="Skill 2", style=ButtonStyle.primary)
        async def skill2(self, interaction_button: discord.Interaction, button: Button):
            if len(skills) > 1:
                await self.skill_action(interaction_button, skills[1])

    await interaction.channel.send(f"🎯 `{players[uid]['name']}` - chọn kỹ năng!", view=SkillView())

async def handle_companion_action(interaction, battle_id, comp_id):
    comp_owner = comp_id.split("_")[0]
    comp = players[comp_owner].get("battle_companion", {}).get("data")
    offensives = comp.get("offensives", [])
    skill = offensives[0] if offensives else None
    if not skill:
        await interaction.channel.send(f"🔸 {comp['name']} không có kỹ năng tấn công!")
        return

    enemies = [eid for eid in battles[battle_id]["hp"] if eid != comp_id and eid.split("_")[0] != comp_owner and battles[battle_id]["hp"][eid] > 0]
    if not enemies:
        return

    target = random.choice(enemies)
    await execute_pvp_action(interaction, battle_id, comp_id, skill["id"], target_id=target)

async def execute_pvp_action(interaction, battle_id, user_id, skill_id, target_id=None):
    battle = battles[battle_id]
    source_stats = battle["stats"][user_id]
    user_name = battle["names"].get(user_id, "???")
    skill = skills_data.get(skill_id)
    msg = f"✨ **{user_name}** dùng kỹ năng **{skill['name']}**"

    if not skill:
        await interaction.channel.send(f"❌ Kỹ năng `{skill_id}` không tồn tại!")
        return

    if not target_id:
        enemies = [eid for eid in battle["hp"]
                   if eid != user_id and eid.split("_")[0] != user_id.split("_")[0]
                   and battle["hp"][eid] > 0]
        if not enemies:
            return
        target_id = random.choice(enemies)

    target_stats = battle["stats"][target_id]
    target_name = battle["names"].get(target_id, "???")

    # === Mana/Stamina cost
    if skill["type"] == "phys":
        cost = skill.get("stamina_cost", 0)
        if battle["stats"][user_id].get("stamina", 0) < cost:
            await interaction.channel.send(f"❗ {user_name} không đủ stamina.")
            return
        battle["stats"][user_id]["stamina"] -= cost
    elif skill["type"] == "magic":
        cost = skill.get("mana_cost", 0)
        if battle["mana"][user_id] < cost:
            await interaction.channel.send(f"❗ {user_name} không đủ mana.")
            return
        battle["mana"][user_id] -= cost
    elif skill["type"] == "support":
            mana_cost = skill.get("mana_cost", 0)
            if battle["mana"][user_id] < mana_cost:
                await interaction.channel.send(f"❗ {user_name} không đủ mana.")
                return
            battle["mana"][user_id] -= mana_cost
    # === Apply Support Buffs nếu có ===
    if "support" in skill:
        # Tự chọn mục tiêu nếu skill có support không nhắm địch
        if skill.get("has_target", False):
            if not target_id:
                allies = [eid for eid in battle["hp"]
                          if eid.split("_")[0] == user_id.split("_")[0] and battle["hp"][eid] > 0]
                target_id = random.choice(allies)
        else:
            target_id = user_id

        target_stats = battle["stats"].get(target_id)
        target_name = battle["names"].get(target_id, "???")

        for buff in skill.get("support", []):
            stat = buff["stat"]
            amt = buff["amount"]
            is_percent = buff.get("is_percent", False)
            duration = buff.get("duration", 1)

            if stat == "hp":
                max_hp = target_stats["max_hp"]
                healed = int(max_hp * amt / 100) if is_percent else amt
                battle["hp"][target_id] = min(max_hp, battle["hp"][target_id] + healed)
                msg += f"\n💚 {target_name} hồi {healed} HP."

            elif stat == "mana":
                max_mana = target_stats["mana"]
                recovered = int(max_mana * amt / 100) if is_percent else amt
                battle["mana"][target_id] = min(max_mana, battle["mana"][target_id] + recovered)
                msg += f"\n🔋 {target_name} hồi {recovered} mana."

            else:
                battle["active_buffs"].setdefault(target_id, [])
                battle["active_buffs"][target_id].append({
                    "stat": stat,
                    "amount": amt,
                    "is_percent": is_percent,
                    "duration": duration
                })
                msg += f"\n🛡️ {target_name} được buff **{stat} +{amt}{'%' if is_percent else ''}** ({duration} lượt)"

        # === Tính sát thương
    if skill["type"] == "phys":
        atk = source_stats["phys_atk"]
        defense = target_stats["phys_def"]
        pen = source_stats.get("phys_pen", 0)
    elif skill["type"] == "magic":
        atk = source_stats["magic_atk"]
        defense = target_stats["magic_def"]
        pen = source_stats.get("magic_pen", 0)
    else:
        await interaction.channel.send("❗ Kỹ năng không hợp lệ.")
        return

    # Né đòn
    hit_chance = source_stats.get("accuracy", 100) / (source_stats.get("accuracy", 100) + target_stats.get("evasion", 0))
    if random.random() > hit_chance:
        msg += f"\n😵 **{target_name}** đã né đòn!"
        await interaction.channel.send(msg)
        return

    reduction = calculate_damage_reduction(defense, pen)
    raw_damage = atk * skill["scale"]
    is_crit = random.random() < source_stats.get("crit_rate", 0) / 100
    final_dmg = int(raw_damage * (source_stats.get("crit_dmg", 1.5) if is_crit else 1))
    final_dmg = int(final_dmg * (1 - reduction))

    if is_crit:
        msg += " 💥 *Chí mạng!*"

    # Absorb bằng barrier + mana
    absorb = min(final_dmg, battle["barrier"][target_id], battle["mana"][target_id])
    battle["barrier"][target_id] -= absorb
    battle["mana"][target_id] -= absorb
    damage_dealt = final_dmg - absorb

    battle["hp"][target_id] -= damage_dealt
    battle["hp"][target_id] = max(0, battle["hp"][target_id])

    msg += f"\n⚔️ Gây {final_dmg} sát thương lên **{target_name}**"
    if absorb > 0:
        msg += f" ({absorb} bị chặn)"
    if damage_dealt == 0:
        msg += " nhưng không xuyên thủng!"

    # Debuff
    if "debuffs" in skill:
        battle["active_buffs"].setdefault(target_id, [])
        for debuff in skill["debuff"]:
            resist_chance = target_stats.get("effect_res", 0) / 100
            if random.random() < resist_chance:
                msg += f"\n🛡️ **{target_name}** đã kháng {debuff['stat']}!"
                continue
            battle["active_buffs"][target_id].append({
                "stat": debuff["stat"],
                "amount": debuff["amount"],
                "is_percent": debuff.get("is_percent", False),
                "duration": debuff.get("duration", 1)
            })
            msg += f"\n🧪 {target_name} bị **{debuff['stat']}** ({debuff['duration']} lượt)"

    # Lifesteal & Manasteal
    lifesteal = int(damage_dealt * source_stats.get("lifesteal_percent", 0) / 100)
    manasteal = int(damage_dealt * source_stats.get("manasteal_percent", 0) / 100)

    battle["hp"][user_id] = min(source_stats["max_hp"], battle["hp"][user_id] + lifesteal)
    battle["mana"][user_id] = min(source_stats["mana"], battle["mana"][user_id] + manasteal)

    if lifesteal > 0:
        msg += f"\n❤️ Hồi {lifesteal} HP"
    if manasteal > 0:
        msg += f"\n💠 Hồi {manasteal} mana"

    # Phản đòn nếu có
    if target_stats.get("counter", 0) > 0 and battle["hp"][target_id] > 0:
        counter_chance = target_stats["counter"] / 100
        if random.random() < counter_chance:
            counter_dmg = int(target_stats["phys_atk"] * 0.3)
            battle["hp"][user_id] -= counter_dmg
            battle["hp"][user_id] = max(0, battle["hp"][user_id])
            msg += f"\n🔁 **{target_name}** phản đòn gây {counter_dmg} sát thương!"

    # Giảm buff còn lại
    reduce_active_buffs(battle["stats"][user_id])
    reduce_active_buffs(battle["stats"][target_id])

    # Hồi stamina mỗi lượt
    battle["stats"][user_id]["stamina"] = min(
        source_stats["stamina"],
        battle["stats"][user_id].get("stamina", source_stats["stamina"]) + 50
    )

    await interaction.channel.send(msg)

    # Check end
    def team_alive(pid):
        return any(battle["hp"].get(eid, 0) > 0 for eid in battle["hp"] if eid.startswith(pid))

    if not team_alive(battle["players"][0]):
        await interaction.channel.send(f"🏆 **{battle['names'][battle['players'][1]]}** thắng!")
        del battles[battle_id]
        return
    elif not team_alive(battle["players"][1]):
        await interaction.channel.send(f"🏆 **{battle['names'][battle['players'][0]]}** thắng!")
        del battles[battle_id]
        return
    winner = check_battle_end(battle)
    if winner is not None:
        await interaction.channel.send(f"🏆 **{players[winner]['name']}** đã chiến thắng trận đấu!")
        del battles[battle_id]
        return
    # Tiếp tục lượt
    battle["turn_index"] += 1
    await handle_next_turn(interaction, battle_id)


def check_battle_end(battle):
    uids = battle["players"]
    alive_team1 = any(battle["hp"].get(eid, 0) > 0 for eid in battle["hp"] if eid.startswith(uids[0]))
    alive_team2 = any(battle["hp"].get(eid, 0) > 0 for eid in battle["hp"] if eid.startswith(uids[1]))
    return None if (alive_team1 and alive_team2) else (uids[0] if alive_team1 else uids[1])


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

def calculate_damage_reduction(defense, penetration=0, K=4000):
    effective_def = max(0, defense - penetration)
    return effective_def / (effective_def + K)

@tree.command(name="skill", description="Dùng kỹ năng trong trận đấu hoặc đánh boss")
@app_commands.describe(slot="Vị trí kỹ năng (1-4)", boss_type="Loại boss (normal hoặc ultimate)", target="Người nhận kỹ năng nếu có")
async def skill(interaction: discord.Interaction, slot: int, boss_type: str = "normal", target: discord.User = None):
    uid = str(interaction.user.id)
    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return
    boss = ultimate_boss_active if boss_type == "ultimate" else boss_active
    await handle_skill_use(interaction, slot, player, boss=boss, boss_type=boss_type, target_user=target)


    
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
            msg += f"🔹 `{key}` - {item['name']}: {item['desc']} (💰 {item['price']} vàng)\n"
        msg += "\nDùng `/shop item_id=<id> quantity=<số>` để mua."
        await interaction.response.send_message(msg, ephemeral=True)
        return

    if item_id not in ITEMS_DATA:
        await interaction.response.send_message("❗ Vật phẩm không tồn tại.", ephemeral=True)
        return

    item = ITEMS_DATA[item_id]
    total_cost = item["price"] * quantity
    if players[uid]["gold"] < total_cost:
        await interaction.response.send_message(f"❌ Bạn không đủ vàng. Cần {total_cost} vàng.", ephemeral=True)
        return

    # 🆕 Nếu là trang bị tĩnh (equip_static), tạo trang bị và đưa vào inventory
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
                    "vit": 5
                }
            }
            msg += give_equipment(players, uid, new_equipment) + "\n"
    else:
        from rpgbotequipment import give_item
        msg = give_item(players, uid, item_id, quantity)

    players[uid]["gold"] -= total_cost
    save_players()
    await interaction.response.send_message(f"✅ Đã mua {quantity}x {item['name']} với giá {total_cost} vàng.\n{msg}", ephemeral=True)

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
            "xianxia": ["staff", "bow", "sword"]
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

        chosen_id = random.choice(valid_ids)
        new_item = generate_equipment_from_catalog(chosen_id)
        new_item.update({"level": 0, "unlocked": True, "bonus": {}})
        p.setdefault("inventory", []).append(new_item)

        msg = f"🎁 Bạn đã mở **{item.get('name', 'Hộp Vũ Khí')}** và nhận được: `{chosen_id}` (Chưa giám định)."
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
    await interaction.response.send_message(msg)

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
        if scroll_item["amount"] <= 0:
            inv.pop(scroll_index)

        stats = calculate_attributes(players[uid])
        result = identify_equipment(players[uid], self.item_index, player_stats=stats)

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
        await interaction.response.send_message(embed=self.embed, ephemeral=False)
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

    embed = discord.Embed(
        title=title,
        description=f"📦 Độ hiếm: **{rarity}**",
        color=color
    )

    # Thuộc tính chính
    main_stat_text = get_main_attributes_text(item)
    if main_stat_text:
        embed.add_field(name="🔧 Thuộc tính chính", value=main_stat_text, inline=False)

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
    for skill_id, skill_data in passive_skills.items():
        if skill_id in passive:
            level = passive[skill_id]
            max_level = skill_data.get("max_level", 10)
            class_label = skill_data.get("class", "Không rõ")
            effects = skill_data.get("effects_per_level", {})
            current_effect = ", ".join(
                f"{stat}: +{val * level}" for stat, val in effects.items()
            ) if level > 0 else "Chưa có"

            entry = (
                f"\n🔹 **{skill_data['name']}** (`{skill_id}`) (Lv {level}/{max_level})\n"
                f"   🧑‍🎓 Class: `{class_label}`\n"
                f"   📖 {skill_data['desc']}\n"
                f"   🧪 Hiệu ứng hiện tại: {current_effect}"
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
        cost = 1000 * next_level
        if p.get("class") != skill["class"]:
            cost *= 2

        if p.get("gold", 0) < cost:
            await interaction.response.send_message(f"💰 Không đủ vàng (cần {cost} vàng).", ephemeral=True)
            return

        # Tiến hành nâng cấp
        p["gold"] -= cost
        p.setdefault("passive_skills", {})[self.skill_id] = next_level
        save_players()

        effects = skill.get("effects_per_level", {})
        effect_msg = ", ".join(f"{k}: +{v * next_level}" for k, v in effects.items())
        await interaction.response.edit_message(content=(
            f"✅ Đã nâng cấp kỹ năng **{skill['name']}** lên cấp {next_level} (tốn {cost} vàng).\n"
            f"📖 {skill['desc']}\n"
            f"🧪 Hiệu ứng hiện tại: {effect_msg}"
        ), view=UpgradeSkillView(self.skill_id, self.uid))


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
    effect_msg = ", ".join(f"{k}: +{v * level}" for k, v in effects.items())
    msg = (
        f"📘 Kỹ năng **{skill['name']}** - cấp {level}/{skill['max_level']}\n"
        f"📖 {skill['desc']}\n"
        f"🧪 Hiệu ứng hiện tại: {effect_msg if effect_msg else 'Chưa có'}"
    )

    view = UpgradeSkillView(skill_id, uid)
    await interaction.response.send_message(msg, view=view, ephemeral=True)

@tree.command(name="market_sell", description="Đăng bán một vật phẩm từ túi đồ (i) hoặc đồng hành (c).")
@app_commands.describe(source="i = inventory | c = companion", index="Vị trí trong kho hoặc danh sách", price="Giá bán (vàng)")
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
        del companions[index]

    else:
        await interaction.response.send_message("❗ Loại nguồn không hợp lệ. Dùng `i` cho inventory hoặc `c` cho companion.", ephemeral=True)
        return

    # Thêm vào chợ
    market = load_market()
    market.append({
        "seller_id": uid,
        "item": item,
        "price": price
    })
    save_market(market)
    save_players()

    item_name = item.get("item_id", item.get("name", "Vật phẩm"))
    await interaction.response.send_message(f"📦 Đã đăng bán `{item_name}` với giá 💰{price} vàng.", ephemeral=True)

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

        if item_type == "equip":
            rarity = item.get("rarity", "unknown").capitalize()
            bonus_str = ""
            if item.get("identify_count", 0):
                bonus = item.get("bonus", {})
                bonus_parts = [f"{k.upper()}: +{v}" for k, v in bonus.items() if v != 0]
                bonus_str = "\n🔧 " + ", ".join(bonus_parts) if bonus_parts else ""
            embed.add_field(
                name=f"{i+1}. {item_name} (Trang bị - {rarity})",
                value=f"👤 Người bán: <@{seller}> — 💰 {price} vàng{bonus_str}",
                inline=False
            )

        elif item_type == "companion":
            rarity = item.get("rarity", "unknown").capitalize()
            level = item.get("level", 1)
            talent = item.get("talent", "?")
            embed.add_field(
                name=f"{i+1}. {item_name} (Đồng hành - {rarity})",
                value=f"👤 Người bán: <@{seller}> — 💰 {price} vàng\n📊 Cấp: {level} | 🎖️ Talent: {talent}",
                inline=False
            )

        else:
            # Dự phòng cho loại khác
            embed.add_field(
                name=f"{i+1}. {item_name} (Khác)",
                value=f"👤 Người bán: <@{seller}> — 💰 {price} vàng",
                inline=False
            )

    await interaction.response.send_message(embed=embed, ephemeral=True)


@tree.command(name="market_buy", description="Mua một món đồ từ chợ.")
@app_commands.describe(index="Chỉ số vật phẩm muốn mua (từ danh sách)")
async def market_buy(interaction: discord.Interaction, index: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    market = load_market()
    if not (0 <= index < len(market)):
        await interaction.response.send_message("❗ Mã vật phẩm không hợp lệ.", ephemeral=True)
        return

    entry = market[index]
    price = entry["price"]
    item = entry["item"]
    seller_id = entry["seller_id"]

    buyer = players[uid]
    if buyer.get("gold", 0) < price:
        await interaction.response.send_message("💸 Bạn không đủ vàng.", ephemeral=True)
        return

    # Trừ vàng người mua
    buyer["gold"] -= price

    # Thêm vật phẩm tùy theo loại
    item_type = item.get("type")
    if item_type == "equip":
        buyer.setdefault("inventory", []).append(item)
        msg = f"🛒 Bạn đã mua trang bị `{item.get('item_id', 'Không rõ')}` với giá 💰 {price} vàng."
    elif item_type == "companion":
        buyer.setdefault("companions", []).append(item)
        msg = f"🛒 Bạn đã mua đồng hành `{item.get('name', 'Không tên')}` với giá 💰 {price} vàng."
    else:
        await interaction.response.send_message("❗ Loại vật phẩm không được hỗ trợ.", ephemeral=True)
        return

    # Trả vàng cho người bán nếu tồn tại
    if seller_id in players:
        players[seller_id]["gold"] += price

    # Xoá khỏi chợ
    del market[index]
    save_market(market)
    save_players()

    await interaction.response.send_message(msg, ephemeral=True)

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
        f"✨ Bạn đã triệu hồi companion **{new_companion['name']}** "
        f"({new_companion['class'].title()} - {new_companion['rarity'].capitalize()})!\n"
        f"🎖️ Talent: {new_companion['talent']}\n"
        f"📊 Chỉ số: STR: {new_companion['str']}, DEX: {new_companion['dex']}, "
        f"INT: {new_companion['int']}, VIT: {new_companion['vit']}"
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
                f"📊 STR: `{comp['str']}` | DEX: `{comp['dex']}` | INT: `{comp['int']}` | VIT: `{comp['vit']}`"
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

    @discord.ui.button(label="🧠 Học kỹ năng (tốn vàng)", style=discord.ButtonStyle.green)
    async def learn(self, interaction: discord.Interaction, button: discord.ui.Button):
        user_id = str(interaction.user.id)
        if user_id != self.player_id:
            await interaction.response.send_message("⛔ Không phải bạn.", ephemeral=True)
            return

        player = players.get(user_id)
        if not player:
            await interaction.response.send_message("❌ Không tìm thấy người chơi.", ephemeral=True)
            return

        gold_cost = self.next_level * 1000
        if player.get("gold", 0) < gold_cost:
            await interaction.response.send_message(f"💰 Bạn không đủ vàng! Cần `{gold_cost}`.", ephemeral=True)
            return

        # Trừ vàng
        player["gold"] -= gold_cost
        passives = self.companion.setdefault("passives", [])

        # Sau khi học xong, bạn cần lấy lại level thực tế từ companion
        new_level = 1
        existing = next((s for s in passives if s["id"] == self.skill_id), None)
        if existing:
            existing["level"] += 1
            new_level = existing["level"]
        else:
            passives.append({ "id": self.skill_id, "level": 1 })
            new_level = 1

        save_players()
        await interaction.response.send_message(
            f"✅ Đã học/nâng cấp kỹ năng **{companion_passives[self.skill_id]['name']}** lên Lv {new_level}!",
            ephemeral=True)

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

    # Nếu truyền ID thì hiện chi tiết skill
    if id:
        skill = companion_passives.get(id)
        if not skill or skill.get("class") != current_class:
            await interaction.response.send_message(f"❌ Không tìm thấy kỹ năng `{id}` thuộc lớp `{current_class}`.", ephemeral=True)
            return

        current_level = next((s["level"] for s in passives if s["id"] == id), 0)
        max_level = skill.get("max_level", 1)

        embed = discord.Embed(
            title=f"📘 {skill['name']} (Lv {current_level}/{max_level})",
            description=skill["desc"],
            color=discord.Color.blue()
        )
        embed.add_field(name="Class", value=f"`{skill['class']}`", inline=True)
        embed.add_field(name="Chi phí nâng cấp", value=f"`{(current_level + 1) * 1000} vàng`", inline=True)

        # Gửi cùng nút học nếu chưa max
        if current_level < max_level:
            view = LearnPassiveSkillView(user_id, companion, id, current_level + 1)
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    # Không truyền id => liệt kê toàn bộ skill có thể học theo class
    skills = [
        (sid, s) for sid, s in companion_passives.items()
        if s.get("class") == current_class
    ]

    if not skills:
        await interaction.response.send_message(f"⚠️ Không có kỹ năng bị động nào cho class `{current_class}`.", ephemeral=True)
        return

    embed = discord.Embed(
        title=f"📚 Kỹ năng bị động có thể học ({current_class.title()})",
        description=f"🔸 Đồng hành: **{companion['name']}**\n🔸 Đã học: {len(passives)}/14",
        color=discord.Color.orange()
    )

    for sid, skill in skills:
        current_level = next((s["level"] for s in passives if s["id"] == sid), 0)
        embed.add_field(
            name=f"📘 {skill['name']} (Lv {current_level}/{skill.get('max_level', 1)})",
            value=f"{skill['desc']}\n➡️ `/companion_learnable_passives id:{sid}` để xem chi tiết",
            inline=False
        )

    await interaction.response.send_message(embed=embed, ephemeral=True)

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

    skills = load_companion_skills()

    # ✅ Nếu cung cấp skill_id → xem chi tiết
    if skill_id:
        skill = skills.get(skill_id)
        if not skill or not is_offensive_skill(skill):
            await interaction.response.send_message("❌ Không tìm thấy kỹ năng chủ động với ID đó.", ephemeral=True)
            return

        embed = create_offensive_skill_embed(companion)
        if skill_id in companion.get("offensives", []):
            await interaction.response.send_message("✅ Đồng hành đã học kỹ năng này.", embed=embed, ephemeral=True)
        elif len(companion.get("offensives", [])) >= 3:
            await interaction.response.send_message("⚠️ Đồng hành đã học tối đa 3 kỹ năng chủ động.", embed=embed, ephemeral=True)
        elif player["gold"] < skill.get("price", 0):
            await interaction.response.send_message(f"💰 Cần {skill['price']} vàng để học kỹ năng này.", embed=embed, ephemeral=True)
        else:
            view = LearnOffensiveButton(skill_id, skill["name"])
            await interaction.response.send_message(embed=embed, view=view, ephemeral=True)
        return

    # ✅ Nếu không có skill_id → liệt kê danh sách
    filtered = {
        sid: s for sid, s in skills.items()
        if is_offensive_skill(s) and (type_filter is None or s["type"] == type_filter.lower())
    }

    if not filtered:
        await interaction.response.send_message("❌ Không tìm thấy kỹ năng phù hợp.", ephemeral=True)
        return

    msg = f"📘 **Kỹ năng chủ động khả dụng** (type: `{type_filter or 'tất cả'}`):\n\n"
    for sid, s in filtered.items():
        msg += f"• `{sid}`: **{s['name']}** ({s['type']}) - 💰 {s.get('price', 0)} vàng\n"

    msg += "\n💡 Dùng `/show_offensive_skills skill_id:<id>` để xem chi tiết và học."
    await interaction.response.send_message(msg, ephemeral=True)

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
                amt = f"{buff['amount']}%" if buff["is_percent"] else str(buff["amount"])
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
        "📜 **KUSARPG 6.0 BETA Hướng Dẫn & Danh Sách Lệnh**\n\n"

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
        "`/passive_list` – Xem các kỹ năng bị động có thể học\n"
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
            if gid in guild_configs:
                channel_id = guild_configs[gid]["boss_channel_id"]
                channel = bot.get_channel(channel_id)
                if channel:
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
                    await channel.send(embed=embed)
        boss_active = None

    # Tạo boss mới
    boss = random.choice(boss_list)
    stats = calculate_boss_attributes_full(boss)

    boss_active = {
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
            channel_id = guild_configs[gid]["boss_channel_id"]
            channel = bot.get_channel(channel_id)
            if channel:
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
                msg = await channel.send(embed=embed)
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
                channel_id = guild_configs[gid].get("ultimate_boss_channel_id") or guild_configs[gid]["boss_channel_id"]
                channel = bot.get_channel(channel_id)
                if channel:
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
                    await channel.send(embed=embed)
        ultimate_boss_active = None

    boss = random.choice(ultimate_boss_list)
    stats = calculate_boss_attributes_full(boss)

    ultimate_boss_active = {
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
            channel_id = guild_configs[gid].get("ultimate_boss_channel_id") or guild_configs[gid].get("boss_channel_id")
            channel = bot.get_channel(channel_id)
            if channel:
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
                msg = await channel.send(embed=embed)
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
    auto_save.start()
    spawn_boss.start()
    spawn_ultimate_boss.start()
    print(f"✅ Bot đã đăng nhập dưới tên {bot.user}")

token = os.getenv("DISCORD_BOT_TOKEN")
if token:
    bot.run(token)
