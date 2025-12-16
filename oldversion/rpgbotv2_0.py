import discord
from discord import app_commands
from discord.ext import tasks
import asyncio, random, json, os

intents = discord.Intents.default()
intents.message_content = True
bot = discord.Client(intents=intents)
tree = app_commands.CommandTree(bot)

players = {}
battles = {}
boss_active = None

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


def calculate_attributes(p):
    level = p.get("level", 1)
    max_hp = 100 + p["vit"] * 10
    mana = 50 + p["int"] * 5
    stamina = 50 + p["str"] * 5
    phys_atk = 10 + p["str"] * 2
    magic_atk = 10 + p["int"] * 2
    defense = 5 + p["vit"] * 2
    crit_rate = p["dex"] * 0.5
    crit_dmg = 1.5 + p["dex"] * 0.05
    speed = 10 + p["dex"] * 2
    magic_barrier = p["int"] * 3
    xp_required = 100 + (level - 1) * 75
    return {
        "max_hp": max_hp,
        "mana": mana,
        "stamina": stamina,
        "phys_atk": phys_atk,
        "magic_atk": magic_atk,
        "defense": defense,
        "crit_rate": crit_rate,
        "crit_dmg": crit_dmg,
        "speed": speed,
        "magic_barrier": magic_barrier,
        "xp_required": xp_required
    }

def create_player(user: discord.User):
    stats = {
        "name": user.display_name,
        "str": 5,
        "dex": 5,
        "int": 5,
        "vit": 5,
        "level": 1,
        "xp": 0,
        "gold": 0,
        "equipped_skills": ["power_strike", "fireball", "heal", None],
        "mana": 25,
        "stamina": 60,
        "hp": 150  # sẽ cập nhật lại sau khi tính từ chỉ số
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
    guild_configs[gid] = {"boss_channel_id": channel.id}
    save_config()
    await interaction.response.send_message(f"✅ Đã đặt kênh thông báo boss là {channel.mention}")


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

    # Hồi đầy trạng thái
    attr = calculate_attributes(players[uid])
    players[uid]["hp"] = attr["max_hp"]
    players[uid]["mana"] = attr["mana"]
    players[uid]["stamina"] = attr["stamina"]
    save_players()

    await interaction.response.send_message("💤 Bạn đã nghỉ ngơi. HP, Mana và Stamina đã hồi đầy!", ephemeral=True)


@tree.command(name="skills", description="Xem danh sách kỹ năng có thể học")
async def skills(interaction: discord.Interaction):
    if not skills_data:
        await interaction.response.send_message("❗ Hiện không có kỹ năng nào.")
        return
    msg = "📘 **Danh sách kỹ năng có thể học:**\n"
    for key, s in skills_data.items():
        msg += f"\n🔹 **{s['name']}** (`{key}`): {s['desc']} — Giá: {s.get('price', 50)} vàng"
    await interaction.response.send_message(msg)

@tree.command(name="learn", description="Học kỹ năng mới bằng vàng")
@app_commands.describe(skill="Tên mã kỹ năng muốn học")
async def learn(interaction: discord.Interaction, skill: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return
    if skill not in skills_data:
        await interaction.response.send_message("❗ Kỹ năng không tồn tại.", ephemeral=True)
        return

    player = players[uid]
    if "owned_skills" not in player:
        player["owned_skills"] = [s for s in player.get("equipped_skills", []) if s]

    if skill in player["owned_skills"]:
        await interaction.response.send_message("✅ Bạn đã sở hữu kỹ năng này.", ephemeral=True)
        return

    price = skills_data[skill].get("price", 50)
    if player["gold"] < price:
        await interaction.response.send_message(f"❗ Bạn cần {price} vàng để học kỹ năng này.", ephemeral=True)
        return

    player["gold"] -= price
    player["owned_skills"].append(skill)
    save_players()
    await interaction.response.send_message(f"📘 Bạn đã học kỹ năng **{skills_data[skill]['name']}** với giá {price} vàng!")

@tree.command(name="profile", description="Xem thông tin nhân vật của bạn")
async def profile(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    attr = calculate_attributes(p)
    stats = f"🔰 **{p['name']}** - Cấp {p.get('level', 1)}\n"
    stats += f"⭐ XP: {p.get('xp', 0)} / {attr['xp_required']} | 💰 Vàng: {p.get('gold', 0)}\n"
    stats += f"📌 Điểm thuộc tính chưa dùng: {p.get('unspent_points', 0)}\n"
    stats += ("📊 **Chỉ số cơ bản:**\n"
              f"➡️ Sức mạnh (STR): {p['str']}\n"
              f"➡️ Nhanh nhẹn (DEX): {p['dex']}\n"
              f"➡️ Thể lực (VIT): {p['vit']}\n"
              f"➡️ Trí lực (INT): {p['int']}\n")
    stats += ("\n🧮 **Thuộc tính chiến đấu:**\n"
              f"❤️ HP: {p.get('hp', attr['max_hp'])} / {attr['max_hp']}\n"
              f"🛡️ Phòng thủ: {attr['defense']}\n"
              f"⚔️ Tấn công vật lý: {attr['phys_atk']}\n"
              f"🔥 Tấn công phép: {attr['magic_atk']}\n"
              f"💢 Tỉ lệ chí mạng: {attr['crit_rate']}%\n"
              f"💥 Sát thương chí mạng: x{attr['crit_dmg']}\n"
              f"🌀 Khiên phép: {attr['magic_barrier']}\n"
              f"💨 Tốc độ: {attr['speed']}\n"
              f"🧠 Mana: {attr['mana']}\n"
              f"💪 Stamina: {attr['stamina']}\n")
    if "owned_skills" in p:
        skills = [skills_data[k]['name'] for k in p['owned_skills'] if k in skills_data]
        stats += "\n📘 Kỹ năng đã học:\n" + "\n".join(f"🔹 {s}" for s in skills)
    await interaction.response.send_message(stats)

@tree.command(name="addpoint", description="Dùng điểm thuộc tính để tăng chỉ số")
@app_commands.describe(stat="Chỉ số muốn tăng (str, dex, vit, int)")
async def addpoint(interaction: discord.Interaction, stat: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    stat = stat.lower()
    if stat not in ["str", "dex", "vit", "int"]:
        await interaction.response.send_message("❗ Chỉ số không hợp lệ. Dùng: str, dex, vit, int", ephemeral=True)
        return

    if players[uid].get("unspent_points", 0) <= 0:
        await interaction.response.send_message("❗ Bạn không có điểm thuộc tính nào để dùng.", ephemeral=True)
        return

    players[uid][stat] += 1
    players[uid]["unspent_points"] -= 1
    save_players()
    await interaction.response.send_message(f"✅ Đã tăng 1 điểm cho {stat.upper()}! Còn lại: {players[uid]['unspent_points']} điểm.")


@tree.command(name="duel", description="Thách đấu người chơi khác")
@app_commands.describe(target="Người chơi bạn muốn đấu")
async def duel(interaction: discord.Interaction, target: discord.Member):
    uid = str(interaction.user.id)
    tid = target.id
    if uid == tid:
        await interaction.response.send_message("❗ Không thể đấu với chính mình.")
        return
    if uid not in players or tid not in players:
        await interaction.response.send_message("❗ Cả hai người phải có nhân vật.")
        return
    if any(uid in b["players"] or tid in b["players"] for b in battles.values()):
        await interaction.response.send_message("❗ Một trong hai đang trong trận đấu.")
        return

    stats1 = calculate_attributes(players[uid])
    stats2 = calculate_attributes(players[tid])
    battle_id = f"{uid}_{tid}_{random.randint(1000,9999)}"
    battles[battle_id] = {
        "players": [uid, tid],
        "hp": {uid: stats1["hp"], tid: stats2["hp"]},
        "barrier": {uid: stats1["magic_barrier"], tid: stats2["magic_barrier"]},
        "turn": uid if stats1["spd"] >= stats2["spd"] else tid
    }
    await interaction.response.send_message(f"⚔️ Trận đấu giữa {players[uid]['name']} và {players[tid]['name']} đã bắt đầu!")

@tree.command(name="skill", description="Dùng kỹ năng trong trận đấu hoặc đánh boss")
@app_commands.describe(slot="Vị trí kỹ năng (1-4)")
async def skill(interaction: discord.Interaction, slot: int):
    uid = str(interaction.user.id)
    if not (1 <= slot <= 4):
        await interaction.response.send_message("❗ Vị trí kỹ năng phải từ 1 đến 4.", ephemeral=True)
        return

    player = players.get(uid)
    if not player:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    skill_key = player["equipped_skills"][slot - 1]
    if not skill_key:
        await interaction.response.send_message("❗ Chưa trang bị kỹ năng ở vị trí này.", ephemeral=True)
        return

    skill = skills_data.get(skill_key)
    stats = calculate_attributes(player)
    damage = 0

    if skill["type"] == "phys":
        if player["stamina"] < skill["stamina_cost"]:
            await interaction.response.send_message("❗ Không đủ stamina.", ephemeral=True)
            return
        player["stamina"] -= skill["stamina_cost"]
        damage = int(stats["phys_atk"] * skill["scale"])

    elif skill["type"] == "magic":
        if player["mana"] < skill["mana_cost"]:
            await interaction.response.send_message("❗ Không đủ mana.", ephemeral=True)
            return
        player["mana"] -= skill["mana_cost"]
        damage = int(stats["magic_atk"] * skill["scale"])

    elif skill["type"] == "support":
        if player["mana"] < skill["mana_cost"]:
            await interaction.response.send_message("❗ Không đủ mana.", ephemeral=True)
            return
        player["mana"] -= skill["mana_cost"]
        healed = int(stats["hp"] * skill["heal_percent"])

        for battle_id, battle in battles.items():
            if uid in battle["players"]:
                battle["hp"][uid] = min(stats["hp"], battle["hp"][uid] + healed)
                battle["turn"] = [x for x in battle["players"] if x != uid][0]
                await interaction.response.send_message(f"💚 Bạn đã hồi {healed} HP.")
                return
        await interaction.response.send_message(f"💚 Bạn đã tự hồi {healed} HP. (PVE - chưa lưu trạng thái)")
        return

    # PvP
    for battle_id, battle in battles.items():
        if uid in battle["players"]:
            if battle["turn"] != uid:
                await interaction.response.send_message("⏳ Chưa tới lượt bạn.", ephemeral=True)
                return
            opponent_id = [x for x in battle["players"] if x != uid][0]
            barrier = battle["barrier"].get(opponent_id, 0)
            if barrier >= damage:
                battle["barrier"][opponent_id] -= damage
                final_dmg = 0
            else:
                damage -= barrier
                battle["barrier"][opponent_id] = 0
                battle["hp"][opponent_id] -= damage
                final_dmg = damage
            msg = f"⚔️ **{player['name']}** dùng **{skill['name']}** gây {final_dmg} sát thương vào **{players[opponent_id]['name']}**!"
            if battle["hp"][opponent_id] <= 0:
                del battles[battle_id]
                msg += f"\n🏆 **{player['name']}** đã chiến thắng!"
            else:
                battle["turn"] = opponent_id
            await interaction.response.send_message(msg)
            return

    # PvE
    global boss_active
    if boss_active:
        if uid in boss_active.get("hp_by", {}) and boss_active["hp_by"][uid] <= 0:
            await interaction.response.send_message("💀 Bạn đã bị hạ gục và không thể tấn công.", ephemeral=True)
            return
        boss_active["current_hp"] -= damage
        boss_active.setdefault("hit_by", {})[uid] = boss_active["hit_by"].get(uid, 0) + damage
        boss_active["last_hit_by"] = uid
        if uid not in boss_active.get("hp_by", {}):
            boss_active.setdefault("hp_by", {})[uid] = stats["max_hp"]
        msg = f"🔥 Bạn dùng **{skill['name']}** gây {damage} sát thương lên **{boss_active['name']}**!"
        if boss_active["current_hp"] <= 0:
            msg += f"\n🏆 Boss **{boss_active['name']}** đã bị tiêu diệt!"
            killer = boss_active.get("last_hit_by")
            if killer and killer in players:
                msg += f"\n💥 **{players[killer]['name']}** là người tung đòn kết liễu!"
            total_dmg = sum(boss_active["hit_by"].values())
            reward_xp = boss_active["xp"]
            reward_gold = boss_active["gold"]

            for pid, dmg in boss_active["hit_by"].items():
                if dmg <= 0 or pid not in players:
                    continue

                p = players[pid]
                ratio = dmg / total_dmg  # Tính % sát thương
                gain_xp = int(reward_xp * ratio)
                gain_gold = int(reward_gold * ratio)

                p["xp"] += gain_xp
                p["gold"] += gain_gold

                level_up_msg = ""
                while p["xp"] >= calculate_attributes(p)["xp_required"]:
                    p["xp"] -= calculate_attributes(p)["xp_required"]
                    p["level"] += 1
                    p["unspent_points"] = p.get("unspent_points", 0) + 3
                    level_up_msg += f"\n⬆️ **{p['name']}** đã lên cấp {p['level']}! Nhận 3 điểm thuộc tính."
                    save_players()
                msg += f"\n🎉 **{p['name']}** nhận {gain_xp} XP và {gain_gold} vàng!{level_up_msg}"

            boss_active = None

        else:
            targets = [u for u, hp in boss_active["hp_by"].items() if hp > 0]
            if targets:
                victim = random.choice(targets)
                dmg2 = random.randint(10, 25)
                boss_active["hp_by"][victim] -= dmg2
                boss_active["hp_by"][victim] = max(0, boss_active["hp_by"][victim])
                msg += f"\n☠️ Boss phản công **{players[victim]['name']}** gây {dmg2} sát thương!"
                if boss_active["hp_by"][victim] <= 0:
                    msg += f"\n💀 **{players[victim]['name']}** đã bị hạ gục!"
        await interaction.response.send_message(msg)
        return

    await interaction.response.send_message("❗ Bạn không trong trận đấu hoặc không có boss để đánh.", ephemeral=True)

@tree.command(name="status", description="Xem trạng thái hiện tại của bạn")
async def status(interaction: discord.Interaction):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    p = players[uid]
    attr = calculate_attributes(p)

    # HP hiện tại (nếu đang đánh boss hoặc PvP)
    current_hp = p.get('hp', attr['max_hp'])  # mặc định đầy nếu không trong chiến đấu
    current_mana = p.get("mana", attr["mana"])
    current_stamina = p.get("stamina", attr["stamina"])

    # Nếu đang đánh boss
    if boss_active and uid in boss_active.get("hp_by", {}):
        current_hp = boss_active["hp_by"][uid]

    # Nếu đang PvP
    for b in battles.values():
        if uid in b.get("hp", {}):
            current_hp = b["hp"][uid]

    msg = (f"📊 **Trạng thái hiện tại của {p['name']}**:\n"
           f"❤️ HP: {current_hp} / {attr['max_hp']}\n"
           f"🧠 Mana: {current_mana} / {attr['mana']}\n"
           f"💪 Stamina: {current_stamina} / {attr['stamina']}")
    
    await interaction.response.send_message(msg, ephemeral=True)

@tree.command(name="boss", description="Xem thông tin boss hiện tại")
async def boss(interaction: discord.Interaction):
    global boss_active
    if not boss_active:
        await interaction.response.send_message("❗ Hiện không có boss nào đang hoạt động.", ephemeral=True)
        return

    msg = f"👹 **{boss_active['name']}** — {boss_active['current_hp']} / {boss_active['max_hp']} HP\n"

    if boss_active.get("hit_by"):
        msg += "\n📊 **Top người chơi gây sát thương:**\n"
        sorted_damagers = sorted(boss_active["hit_by"].items(), key=lambda x: x[1], reverse=True)
        for i, (uid, dmg) in enumerate(sorted_damagers[:10], 1):  # top 10
            player_name = players.get(str(uid), {}).get("name", f"<@{uid}>")
            msg += f"{i}. {player_name}: {dmg} sát thương\n"
    else:
        msg += "\n⚠️ Chưa ai tấn công boss này."

    await interaction.response.send_message(msg)


@tasks.loop(minutes=5)
async def auto_save():
    save_players()
    print("💾 Đã lưu dữ liệu người chơi.")

@tasks.loop(minutes=3)
async def spawn_boss():
    global boss_active
    if boss_active: return
    boss = random.choice(boss_list)
    boss_active = {
        "name": boss["name"],
        "max_hp": boss["hp"],
        "current_hp": boss["hp"],
        "xp": boss["xp"],
        "gold": boss["gold"],
        "hit_by": {},
        "hp_by": {}
    }

    for guild in bot.guilds:
        gid = str(guild.id)
        if gid in guild_configs:
            channel_id = guild_configs[gid]["boss_channel_id"]
            channel = bot.get_channel(channel_id)
            if channel:
                await channel.send(f"⚠️ Boss **{boss['name']}** đã xuất hiện với {boss['hp']} HP! Dùng `/skill` để tấn công!")

@bot.event
async def on_ready():
    await tree.sync()
    load_players()
    auto_save.start()
    spawn_boss.start()
    print(f"✅ Bot đã đăng nhập dưới tên {bot.user}")

token = os.getenv("DISCORD_BOT_TOKEN")
if token:
    bot.run(token)
