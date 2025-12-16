import discord
from discord import ui
from discord.ui import View, Button
from discord import app_commands
from discord.ext import tasks
import asyncio, random, json, os
from rpgbotequipment import RARITY_COLORS_RGB, RARITY_COLORS,give_item,dismantle_equipment,calculate_boss_attributes_full, apply_equipment_stats,generate_equipment_from_catalog, identify_equipment, format_equipment, get_random_loot_for_boss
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

def calculate_attributes(p):
    base = {
        "str": p.get("str", 5),
        "dex": p.get("dex", 5),
        "int": p.get("int", 5),
        "vit": p.get("vit", 5),
        "lck": p.get("lck", 5)
    }
    p.setdefault("active_buffs", [])
    # ➕ Cộng STR/DEX/INT/VIT từ passive vào base
    passive = p.get("passive_skills", {})
    for skill_id, level in passive.items():
        skill = passive_skills.get(skill_id)
        if not skill:
            continue
        effects = skill.get("effects_per_level", {})
        for stat, value_per_level in effects.items():
            if stat in base:
                base[stat] += value_per_level * level

    equipped = p.get("equipped_items", {})
    player_class = p.get("class", None)
    final = apply_equipment_stats(base.copy(), equipped, EQUIPMENT_LIBRARY, player_class)

    final["xp_required"] = 100 + (p.get("level", 1) - 1) * 242
    final["aggro"] = 100  # Mặc định
    final["lifesteal_percent"] = 0
    final["manasteal_percent"] = 0
    final["phys_pen"] = 0
    final["magic_pen"] = 0

    # ➕ Cộng các hiệu ứng khác từ passive vào final
    for skill_id, level in passive.items():
        skill = passive_skills.get(skill_id)
        if not skill:
            continue
        effects = skill.get("effects_per_level", {})
        for stat, value_per_level in effects.items():
            if stat not in base:  # Chỉ cộng nếu không phải str/dex/int/vit/lck
                bonus = value_per_level * level
                final[stat] = final.get(stat, 0) + bonus

    # Sau khi tính toán base + passive + equipment
    buffs = p.get("active_buffs", [])
    for buff in buffs:
        stat = buff["stat"]
        amount = buff["amount"]
        is_percent = buff.get("is_percent", False)

        if is_percent:
            bonus = int(base.get(stat, 0) * amount)
        else:
            bonus = amount

        final[stat] = final.get(stat, 0) + bonus
    return final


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
@app_commands.describe(class_name="Tên class muốn chọn (mage, warrior, rogue, tank, bandit)")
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
        "bandit": "lck"
    }

    weapon_map = {
        "warrior": "sword",
        "tank": "shield",
        "mage": "staff",
        "rogue": "dagger",
        "bandit": "dagger"
    }

    if class_name not in valid_classes:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: mage, warrior, rogue, tank, bandit", ephemeral=True)
        return

    p = players[uid]
    if p.get("class") == class_name:
        await interaction.response.send_message("⚠️ Bạn đã ở class này rồi.", ephemeral=True)
        return

    if p.get("class_changed", False):
        if p["gold"] < 500000:
            await interaction.response.send_message("❌ Bạn không đủ 50,000 vàng để đổi class.", ephemeral=True)
            return
        p["gold"] -= 500000
        msg = f"🔁 Đã đổi class thành **{class_name.upper()}** với giá 50,000 vàng!"
    else:
        p["class_changed"] = True
        msg = f"✅ Đã chọn class đầu tiên: **{class_name.upper()}** (miễn phí)."

    p["class"] = class_name

    weapon_id = weapon_map[class_name]
    starter_weapon = {
        "type": "equip",
        "item_id": weapon_id,
        "rarity": "uncommon",
        "power": 2,
        "identified": True,
        "unlocked": True,
        "level": 0,
        "bonus": {
            "str": 10,
            "dex": 10,
            "int": 10,
            "vit": 10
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
    if item.get("type") != "equip" or not item.get("identified", False):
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

    save_players()
    await interaction.response.send_message(msg)


@tree.command(name="unequip", description="Gỡ một món đồ và đưa vào kho")
@app_commands.describe(slot="Loại trang bị muốn gỡ (sword, armor, helmet, glove, boots)")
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
    # Hồi đầy trạng thái
    attr = calculate_attributes(players[uid])
    players[uid]["hp"] = attr["max_hp"]
    players[uid]["mana"] = attr["mana"]
    players[uid]["stamina"] = attr["stamina"]
    players[uid]["active_buffs"] = []
    save_players()

    await interaction.response.send_message("💤 Bạn đã nghỉ ngơi. HP, Mana và Stamina đã hồi đầy!", ephemeral=True)


@tree.command(name="passives_list", description="Xem danh sách kỹ năng bị động theo class")
@app_commands.describe(class_name="Tên class (warrior, mage, rogue, tank)")
async def passives_list(interaction: discord.Interaction, class_name: str):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    class_name = class_name.lower()
    if class_name not in ["warrior", "mage", "rogue", "tank", "bandit"]:
        await interaction.response.send_message("❗ Class không hợp lệ. Dùng: warrior, mage, rogue, tank, bandit", ephemeral=True)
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
        await interaction.response.send_message(f"❗ Loại kỹ năng không hợp lệ. Chọn một trong: {', '.join(allowed_types)}", ephemeral=True)
        return

    msg = f"📘 **Danh sách kỹ năng có thể học{' (lọc theo ' + type + ')' if type else ''}:**\n"
    count = 0
    for key, s in skills_data.items():
        if type and s["type"] != type:
            continue

        weapon_type = s.get("weapon_type", "any")
        weapon_text = "mọi loại vũ khí" if weapon_type == "any" else f"vũ khí loại `{weapon_type}`"
        msg += f"\n🔹 **{s['name']}** (`{key}`): — {s.get('price', 50)} vàng — Dùng với {weapon_text}"
        count += 1

    if count == 0:
        msg += "\n❗ Không có kỹ năng nào thuộc loại này."

    await interaction.response.send_message(msg)


@tree.command(name="learn", description="Học một kỹ năng mới")
@app_commands.describe(skill="Tên kỹ năng bạn muốn học")
async def learn(interaction: discord.Interaction, skill: str):
    await interaction.response.defer(ephemeral=True)  # Giữ kết nối

    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.followup.send("❗ Bạn chưa tạo nhân vật!", ephemeral=True)
        return

    if skill not in skills_data:
        await interaction.followup.send("❗ Kỹ năng không tồn tại!", ephemeral=True)
        return

    p = players[uid]
    if skill in p["equipped_skills"]:
        await interaction.followup.send("📖 Bạn đã học kỹ năng này rồi.", ephemeral=True)
        return

    price = skills_data[skill].get("price", 100)
    if p["gold"] < price:
        await interaction.followup.send(f"💰 Bạn không đủ vàng để học kỹ năng này ({price} vàng).", ephemeral=True)
        return

    p["gold"] -= price
    p.setdefault("owned_skills", []).append(skill)
    save_players()  # Hoặc save vào file nếu có

    await interaction.followup.send(
        f"📘 Bạn đã học kỹ năng **{skills_data[skill]['name']}** với giá {price} vàng!",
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
        "tank": "Đỡ đòn"
    }.get(p.get("class", "unemployed"), "Không rõ")

    stats = f"🔰 **{p['name']}** - Cấp {p.get('level', 1)}\n"
    stats += f"🎯 Nghề nghiệp: {class_vi}\n"
    stats += f"⭐ XP: {p.get('xp', 0)} / {attr['xp_required']} | 💰 Vàng: {p.get('gold', 0)}\n"
    stats += f"📌 Điểm thuộc tính chưa dùng: {p.get('unspent_points', 0)}\n"
    # Tính tổng bonus từ trang bị đã giám định
    total_bonus = {"str": 0, "dex": 0, "vit": 0, "int": 0, "lck": 0}
    # ➕ Cộng thêm bonus từ kỹ năng bị động
    for skill_id, level in p.get("passive_skills", {}).items():
        skill = passive_skills.get(skill_id)
        if not skill:
            continue
        effects = skill.get("effects_per_level", {})
        for key in ["str", "dex", "vit", "int"]:
            if key in effects:
                total_bonus[key] += effects[key] * level
    for item in p.get("equipped_items", {}).values():
        if not isinstance(item, dict):
            continue
        if item.get("type") != "equip" or not item.get("identified", False):
            continue
        bonus = item.get("bonus", {})
        for key in total_bonus:
            total_bonus[key] += bonus.get(key, 0)

    stats += ("📊 **Chỉ số cơ bản:**\n"
            f"➡️ Sức mạnh (STR): {p['str']} (+{total_bonus['str']})\n"
            f"➡️ Nhanh nhẹn (DEX): {p['dex']} (+{total_bonus['dex']})\n"
            f"➡️ Thể lực (VIT): {p['vit']} (+{total_bonus['vit']})\n"
            f"➡️ Trí lực (INT): {p['int']} (+{total_bonus['int']})\n"
            f"➡️ May mắn (LCK): {p['lck']} (+{total_bonus['lck']})\n")

    stats += ("\n🧮 **Thuộc tính chiến đấu:**\n"
            f"❤️ HP: {p.get('hp', attr['max_hp'])} / {attr['max_hp']}\n"
            f"🛡️ Phòng thủ vật lý: {attr.get('phys_def', 0)}\n"
            f"🪄 Phòng thủ phép: {attr.get('magic_def', 0)}\n"
            f"⚔️ Tấn công vật lý: {attr['phys_atk']}\n"
            f"🔥 Tấn công phép: {attr['magic_atk']}\n"
            f"💢 Tỉ lệ chí mạng: {attr['crit_rate']}%\n"
            f"💥 Sát thương chí mạng: x{attr['crit_dmg']}\n"
            f"🌀 Khiên phép: {attr['magic_barrier']}\n"
            f"💨 Tốc độ: {attr['speed']}\n"
            f"🧠 Mana: {attr['mana']}\n"
            f"💪 Stamina: {attr['stamina']}\n"
            f"🎯 Chính xác: {attr['accuracy']}\n"
            f"🩸 Né tránh: {attr['evasion']}\n"
            f"🔁 Phản kích: {attr['counter']}\n"
            f"⛔ Kháng phản kích: {attr['counter_resist']}\n"
            f"🗡️ Xuyên giáp vật lý: {attr.get('phys_pen', 0)}\n"
            f"🔮 Xuyên giáp phép: {attr.get('magic_pen', 0)}\n"
            f"❤️‍🩹 Hút HP: {attr.get('lifesteal_percent', 0)}%\n"
            f"🔋 Hút MP: {attr.get('manasteal_percent', 0)}%\n")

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
        "ring": "Nhẫn"
    }

    for slot, item in equipped.items():
        if item.get("type") != "equip":
            continue

        name = item.get("item_id", "???")
        rarity = item.get("rarity", "common")
        color_name = RARITY_COLORS.get(rarity, "Trắng")
        power = item.get("power", 1)
        identified = item.get("identified", False)
        bonus = item.get("bonus", {})
        level = item.get("level", 0)
        stars = f"{level} ⭐" if level > 0 else ""
        value = f"{name} - {color_name} +{power} {stars}".strip()

        if identified and bonus:
            stat_names = {"str": "STR", "dex": "DEX", "int": "INT", "vit": "VIT"}
            stats_text = ", ".join(f"{stat_names.get(k, k.upper())} +{v}" for k, v in bonus.items())
            value += f"\n✨ {stats_text}"
        elif not identified:
            value += "\n🔒 Chưa giám định"

        embed.add_field(
            name=f"🔹 {slot_names.get(slot, slot)}",
            value=value,
            inline=False
        )

    await interaction.response.send_message(embed=embed, ephemeral=True)


@tree.command(name="addpoint", description="Dùng điểm thuộc tính để tăng chỉ số")
@app_commands.describe(
    stat="Chỉ số muốn tăng (str, dex, vit, int, lck)",
    amount="Số điểm muốn dùng (mặc định: 1)"
)
async def addpoint(interaction: discord.Interaction, stat: str, amount: int = 1):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    stat = stat.lower()
    if stat not in ["str", "dex", "vit", "int", "lck"]:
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
    stats1 = calculate_attributes(players[uid])
    stats2 = calculate_attributes(players[tid])
    battle_id = f"{uid}_{tid}_{random.randint(1000,9999)}"
    battles[battle_id] = {
        "players": [uid, tid],
        "hp": {uid: stats1["max_hp"], tid: stats2["max_hp"]},
        "barrier": {uid: stats1["magic_barrier"], tid: stats2["magic_barrier"]},
        "turn": uid if stats1["speed"] >= stats2["speed"] else tid
    }

    await interaction.edit_original_response(
        content=f"⚔️ Trận đấu giữa **{players[uid]['name']}** và **{players[tid]['name']}** đã bắt đầu!",
        view=None
    )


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

def calculate_damage_reduction(defense, penetration=0, K=1000):
    effective_def = max(0, defense - penetration)
    return effective_def / (effective_def + K)

@tree.command(name="skill", description="Dùng kỹ năng trong trận đấu hoặc đánh boss")
@app_commands.describe(slot="Vị trí kỹ năng (1-4)", boss_type="Loại boss (normal hoặc ultimate)")
async def skill(interaction: discord.Interaction, slot: int, boss_type: str = "normal"):
    global boss_active, ultimate_boss_active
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
    msg = ""
    equipped_weapon = player.get("equipped_items", {}).get("weapon", {})
    weapon_id = equipped_weapon.get("item_id")
    weapon_data = EQUIPMENT_LIBRARY.get(weapon_id, {})
    current_weapon_type = weapon_data.get("weapon_type", None)

    if skill.get("weapon_type", "any") != "any":
        if skill["weapon_type"] != current_weapon_type:
            await interaction.response.send_message(
                f"❗ Kỹ năng **{skill['name']}** yêu cầu vũ khí loại **{skill['weapon_type']}**, "
                f"nhưng bạn đang dùng **{current_weapon_type or 'không rõ'}**.",
                ephemeral=True
            )
            return

    msg = f"✨ Bạn dùng **{skill['name']}**."
    if skill["type"] == "phys":
        if player["stamina"] < skill["stamina_cost"]:
            await interaction.response.send_message("❗ Không đủ stamina.", ephemeral=True)
            return
        player["stamina"] -= skill["stamina_cost"]
        base_dmg = stats["phys_atk"] * skill["scale"]
        is_crit = random.random() < stats.get("crit_rate", 0) / 100
        damage = int(base_dmg * (stats.get("crit_dmg", 1.5) if is_crit else 1))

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

    if "support" in skill:
        player.setdefault("active_buffs", [])
        for buff in skill["support"]:
            stat = buff["stat"]
            amt = buff["amount"]
            is_percent = buff.get("is_percent", False)
            duration = buff.get("duration", 0)

            if stat == "hp":
                healed = int(stats["max_hp"] * amt / 100) if is_percent else amt
                player["hp"] = min(stats["max_hp"], player.get("hp", stats["max_hp"]) + healed)
                msg += f"\n💚 Bạn hồi {healed} HP."
                if boss_type == "ultimate":
                    if uid in ultimate_boss_active.get("hp_by", {}):
                        ultimate_boss_active["hp_by"][uid] = player["hp"]
                else:
                    if uid in boss_active.get("hp_by", {}):
                        boss_active["hp_by"][uid] = player["hp"]
            elif stat == "mana":
                recovered = int(stats["mana"] * amt / 100) if is_percent else amt
                player["mana"] = min(stats["mana"], player["mana"] + recovered)
                msg += f"\n🔋 Bạn hồi {recovered} mana."
            else:
                player["active_buffs"].append({
                    "stat": stat,
                    "amount": amt,
                    "is_percent": is_percent,
                    "duration": duration
                })
                msg += f"\n🛡️ Buff {stat} +{amt}{'%' if is_percent else ''} ({duration} lượt)."

    if skill["type"] == "support":
        await interaction.response.send_message(msg)
        return

    target_boss = ultimate_boss_active if boss_type == "ultimate" else boss_active
    if target_boss:
        if uid in target_boss.get("hp_by", {}) and target_boss["hp_by"][uid] <= 0:
            await interaction.response.send_message("💀 Bạn đã bị hạ gục.", ephemeral=True)
            return

        boss_stats = calculate_boss_attributes_full(target_boss)

        isMissed = False
        hit_chance = stats.get("accuracy", 100) / (stats.get("accuracy", 100) + boss_stats.get("evasion", 0))
        if random.random() > hit_chance:
            msg = f"😵 Boss **{target_boss['name']}** đã né đòn của bạn!"
            isMissed = True

        if not isMissed:
            if skill["type"] == "phys":
                boss_def = boss_stats.get("phys_def", 0)
                penetration = stats.get("phys_pen", 0)
            elif skill["type"] == "magic":
                boss_def = boss_stats.get("magic_def", 0)
                penetration = stats.get("magic_pen", 0)
            else:
                boss_def = 0
                penetration = 0

            reduction_rate = calculate_damage_reduction(boss_def, penetration)

            final_dmg = int(damage * (1 - reduction_rate))

            lifesteal = int(final_dmg * stats.get("lifesteal_percent", 0) / 100)
            manasteal = int(final_dmg * stats.get("manasteal_percent", 0) / 100)
            player["hp"] = min(stats["max_hp"], player.get("hp", stats["max_hp"]) + lifesteal)
            player["mana"] = min(stats["mana"], player.get("mana", stats["mana"]) + manasteal)

            # Trừ vào magic_barrier trước nếu có
            if target_boss.get("magic_barrier", 0) > 0:
                barrier = target_boss["magic_barrier"]
                if final_dmg <= barrier:
                    target_boss["magic_barrier"] -= final_dmg
                    msg += f"\n🛡️ Sát thương bị hấp thụ bởi **lá chắn phép**. (Còn {target_boss['magic_barrier']} điểm)"
                    final_dmg = 0
                else:
                    target_boss["magic_barrier"] = 0
                    final_dmg -= barrier
                    msg += f"\n🛡️ Lá chắn phép bị phá vỡ!"

            # Sau đó trừ máu nếu còn sát thương
            if final_dmg > 0:
                target_boss["current_hp"] -= final_dmg
            target_boss.setdefault("hit_by", {})[uid] = target_boss["hit_by"].get(uid, 0) + final_dmg
            target_boss["last_hit_by"] = uid
            if uid not in target_boss.get("hp_by", {}):
                target_boss.setdefault("hp_by", {})[uid] = stats["max_hp"]

            msg += f"\n🔥 Bạn dùng **{skill['name']}** gây {final_dmg} sát thương lên **{target_boss['name']}**!"

        if target_boss["current_hp"] <= 0:
            msg += handle_boss_defeated(target_boss, "ultimate" if target_boss == ultimate_boss_active else "normal")
            await interaction.response.send_message(msg)
            return


        else:
            msg += boss_counter_attack(uid, target_boss)

        player["stamina"] = min(stats["stamina"], player.get("stamina", stats["stamina"]) + 30)
        reduce_active_buffs(player)
        await interaction.response.send_message(msg)
        return

    await interaction.response.send_message("❗ Không có boss để tấn công và bạn không trong trận đấu.", ephemeral=True)

def reduce_active_buffs(p):
    if "active_buffs" not in p:
        return
    new_buffs = []
    for buff in p["active_buffs"]:
        buff["duration"] -= 1
        if buff["duration"] > 0:
            new_buffs.append(buff)
    p["active_buffs"] = new_buffs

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
            if item.get("type") == "equip" and not item.get("identified", False) and item.get("rarity", "").lower() == rarity:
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

    start_index = (page - 1) * items_per_page
    end_index = start_index + items_per_page

    embed = discord.Embed(
        title=f"🎒 Kho đồ của bạn — Trang {page}/{max_page}",
        color=discord.Color.green()
    )

    # Gộp các item có thể cộng dồn (non-equip)
    from collections import defaultdict

    stackables = defaultdict(int)
    unique_equipments = []

    for item in inv:
        if item.get("type") == "equip":
            unique_equipments.append(item)
        else:
            key = item.get("id") or item.get("name")
            stackables[key] += item.get("amount", 1)

    # Gộp stackable items lại thành list
    stacked_items = [{"type": "stacked", "item_id": k, "amount": v} for k, v in stackables.items()]

    # Kết hợp cả 2
    all_items = unique_equipments + stacked_items

    # Phân trang
    start_index = (page - 1) * items_per_page
    end_index = start_index + items_per_page
    page_items = all_items[start_index:end_index]

    # Hiển thị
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
                "identified": True,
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
        p["unspent_points"] = p.get("str", 0) + p.get("dex", 0) + p.get("vit", 0) + p.get("int", 0)
        p["str"] = p["dex"] = p["vit"] = p["int"] = 0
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
            "rogue": ["bow", "crossbow", "dagger", "sword"]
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


def boss_counter_attack(uid, boss_obj):
    global players

    if not boss_obj:
        return ""

    alive_targets = [u for u, hp in boss_obj.get("hp_by", {}).items() if hp > 0]
    if not alive_targets:
        return ""

    weights = []
    for u in alive_targets:
        aggro = calculate_attributes(players[u]).get("aggro", 100)
        weights.append(aggro)

    if not weights or sum(weights) == 0:
        return ""

    import random
    victim = random.choices(alive_targets, weights=weights, k=1)[0]
    victim_data = players.get(victim)
    stats = calculate_attributes(victim_data)

    # ✅ Dùng calculate_boss_attributes_full để lấy atk & accuracy
    boss_stats = calculate_boss_attributes_full(boss_obj)
    atk_type = boss_obj.get("atk_type", "physical")  # "physical" | "magic"
    boss_atk = boss_stats["phys_atk"] if atk_type == "physical" else boss_stats["magic_atk"]
    boss_accuracy = boss_stats.get("accuracy", 100)

    # Gây sát thương ngẫu nhiên trong khoảng ±20%
    dmg = random.randint(int(boss_atk * 0.8), int(boss_atk * 1.2))

    # Né tránh của nạn nhân
    victim_evasion = stats.get("evasion", 0)
    hit_chance = boss_accuracy / (boss_accuracy + victim_evasion)
    if random.random() > hit_chance:
        return f"\n🌀 Boss cố gắng tấn công **{victim_data['name']}** nhưng bị né tránh!"

    absorbable = 0
    raw_hp_loss = dmg

    # ✅ Dùng defense để giảm cả phép và vật lý
    if atk_type == "physical":
        defense_value = stats.get("phys_def", 0)
        penetration = boss_stats.get("phys_pen", 0)
    else:
        defense_value = stats.get("magic_def", 0)
        penetration = boss_stats.get("magic_pen", 0)
    reduction = calculate_damage_reduction(defense_value, penetration)

    reduced_dmg = int(dmg * (1 - reduction))

    # ✅ Ưu tiên trừ khiên phép (magic barrier + mana), bất kể là phép hay vật lý
    magic_barrier = stats.get("magic_barrier", 0)
    mana = victim_data.get("mana", 0)
    absorbable = min(reduced_dmg, magic_barrier, mana)
    victim_data["mana"] = max(0, mana - absorbable)

    raw_hp_loss = max(0, reduced_dmg - absorbable)
    hp_loss = raw_hp_loss

    boss_obj["hp_by"][victim] -= hp_loss
    boss_obj["hp_by"][victim] = max(0, boss_obj["hp_by"][victim])

    msg = f"\n☠️ Boss phản công **{victim_data['name']}** gây {dmg} sát thương"
    msg += f" (khiên phép chặn {absorbable}, tiêu hao {absorbable} mana)"
    if hp_loss > 0:
        msg += f", mất {hp_loss} HP!"
        boss_obj.setdefault("damage_to_players", {})
        boss_obj["damage_to_players"][victim] = boss_obj["damage_to_players"].get(victim, 0) + hp_loss
    else:
        msg += ", không mất HP!"

    # Phản kích lại boss
    if boss_obj["hp_by"][victim] > 0:
        counter = stats.get("counter", 0)
        boss_stats = calculate_boss_attributes_full(boss_obj)
        resist = boss_stats.get("counter_resist", 0)
        counter_dmg = max(0, counter - resist)

        if counter_dmg > 0:
            # Giảm magic barrier của boss trước
            boss_mbarrier = boss_stats.get("magic_barrier", 0)
            boss_obj.setdefault("mana", boss_stats.get("mana", 0))
            boss_mana = boss_obj["mana"]

            absorbable = min(counter_dmg, boss_mbarrier, boss_mana)
            boss_obj["mana"] = max(0, boss_mana - absorbable)
            raw_hp_loss = max(0, counter_dmg - absorbable)

            # Boss không có def riêng, nhưng vẫn có thể dùng damage reduction nếu cần
            boss_def = boss_stats.get("phys_def", 0)  # hoặc magic_def nếu bạn muốn đa dạng phản kích
            penetration = stats.get("phys_pen", 0)
            reduction = calculate_damage_reduction(boss_def, penetration)
            hp_loss = int(raw_hp_loss * (1 - reduction))

            boss_obj["current_hp"] -= hp_loss
            msg += f"\n🔁 **{victim_data['name']}** phản kích lại Boss gây {counter_dmg} sát thương!"
            if absorbable > 0:
                msg += f" (khiên phép boss chặn {absorbable}, tiêu hao {absorbable} mana)"
            if hp_loss > 0:
                msg += f", boss mất {hp_loss} HP!"
            else:
                msg += ", boss không mất HP!"

            if boss_obj["current_hp"] <= 0:
                msg += handle_boss_defeated(boss_obj, "ultimate" if boss_obj == ultimate_boss_active else "normal")
                return msg

    else:
        msg += f"\n💀 **{victim_data['name']}** đã bị hạ gục!"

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
        gain_xp = int(reward_xp * ratio)
        gain_gold = int(reward_gold * ratio)
        p["xp"] += gain_xp
        p["gold"] += gain_gold

        level_up_msg = ""
        while p["xp"] >= calculate_attributes(p)["xp_required"]:
            p["xp"] -= calculate_attributes(p)["xp_required"]
            p["level"] += 1
            p["unspent_points"] = p.get("unspent_points", 0) + 3
            level_up_msg += f"\n⬆️ **{p['name']}** đã lên cấp {p['level']}!"

        msg += f"\n🎉 **{p['name']}** nhận {gain_xp} XP và {gain_gold} vàng!{level_up_msg}"

        loot = get_random_loot_for_boss(boss_obj, uid=pid, player_stats=calculate_attributes(p), players=players)
        if loot:
            p.setdefault("inventory", []).extend(loot)
            msg += f"\n🎁 **{p['name']}** nhận vật phẩm:"
            for item in loot:
                msg += f"\n{format_equipment(item)}"

    damage_to_players = boss_obj.get("damage_to_players", {})
    if damage_to_players:
        tank_id = max(damage_to_players, key=damage_to_players.get)
        if tank_id in players:
            tank_player = players[tank_id]
            bonus_gold = int(damage_to_players[tank_id] * 0.5)
            tank_player["gold"] += bonus_gold
            msg += f"\n🛡️ **{tank_player['name']}** đã chịu nhiều sát thương nhất và nhận thêm 💰 {bonus_gold} vàng!"

    if boss_type == "ultimate":
        ultimate_boss_active = None
    else:
        boss_active = None

    return msg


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
    scroll_index = next((i for i, it in enumerate(inv) if it.get("effect") == "enchant"), None)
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

class IdentifyButton(ui.View):
    def __init__(self, user_id: str, item_index: int):
        super().__init__(timeout=60)  # Tự động vô hiệu sau 60s
        self.user_id = user_id
        self.item_index = item_index

    @ui.button(label="🔍 Giám định", style=discord.ButtonStyle.primary)
    async def identify_callback(self, interaction: discord.Interaction, button: ui.Button):
        uid = str(interaction.user.id)
        if uid != self.user_id:
            await interaction.response.send_message("❗ Bạn không thể giám định vật phẩm của người khác.", ephemeral=True)
            return

        inv = players[uid].get("inventory", [])
        item = inv[self.item_index]

        if item.get("identified"):
            await interaction.response.send_message("✅ Vật phẩm đã được giám định trước đó.", ephemeral=True)
            return

        scroll_index = next((i for i, iitem in enumerate(inv) if iitem.get("id") == "appraisal"), None)
        if scroll_index is None:
            await interaction.response.send_message("❗ Bạn không có cuộn giám định.", ephemeral=True)
            return

        stats = calculate_attributes(players[uid])
        result = identify_equipment(players[uid], self.item_index, player_stats=stats)

        if result:
            scroll_item = inv[scroll_index]
            if scroll_item.get("amount", 1) > 1:
                scroll_item["amount"] -= 1
            else:
                inv.pop(scroll_index)

            save_players()
            await interaction.response.send_message(f"✅ Đã giám định: {format_equipment(result)}", ephemeral=True)
        else:
            await interaction.response.send_message("❗ Không thể giám định vật phẩm này.", ephemeral=True)


@tree.command(name="inspect", description="Xem thông tin chi tiết vật phẩm trong kho")
@app_commands.describe(index="Chỉ số vật phẩm trong kho (số thứ tự)")
async def inspect(interaction: discord.Interaction, index: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    inv = players[uid].get("inventory", [])
    if not (0 <= index < len(inv)):
        await interaction.response.send_message("❗ Vị trí vật phẩm không hợp lệ.", ephemeral=True)
        return

    item = inv[index]

    if item.get("type") != "equip":
        await interaction.response.send_message("❓ Đây không phải là trang bị.", ephemeral=True)
        return

    name = item.get("item_id", "Trang bị")
    rarity = item.get("rarity", "common")
    power = item.get("power", 1)
    identified = item.get("identified", False)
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

    if identified:
        if bonus:
            stat_display = ""
            enchant_multiplier = 1 + (level * 0.05)
            for stat, base_value in bonus.items():
                scaled_value = int(base_value * enchant_multiplier)
                stat_name = {
                    "str": "Sức mạnh",
                    "dex": "Nhanh nhẹn",
                    "int": "Trí lực",
                    "vit": "Thể lực"
                }.get(stat, stat.upper())

                if level > 0:
                    stat_display += f"• {stat_name} +{base_value} ➤ **+{scaled_value}**\n"
                else:
                    stat_display += f"• {stat_name} +{base_value}\n"

            embed.add_field(name="✨ Chỉ số cộng thêm", value=stat_display, inline=False)
        else:
            embed.add_field(name="✨ Chỉ số cộng thêm", value="Không có chỉ số cộng thêm.", inline=False)

        await interaction.response.send_message(embed=embed, ephemeral=True)

    else:
        embed.description += "\n🔒 Chưa giám định. Dùng cuộn giám định để xem chỉ số."
        view = IdentifyButton(user_id=uid, item_index=index)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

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

@tree.command(name="market_sell", description="Đăng bán một trang bị chưa khóa từ túi đồ.")
@app_commands.describe(index="Vị trí trong kho", price="Giá bán (vàng)")
async def market_sell(interaction: discord.Interaction, index: int, price: int):
    uid = str(interaction.user.id)
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa có nhân vật.", ephemeral=True)
        return

    if price <= 0:
        await interaction.response.send_message("❗ Giá bán phải lớn hơn 0.", ephemeral=True)
        return

    inventory = players[uid].get("inventory", [])
    if not (0 <= index < len(inventory)):
        await interaction.response.send_message("❗ Vị trí không hợp lệ.", ephemeral=True)
        return

    item = inventory[index]
    if item.get("type") != "equip" or not item.get("unlocked", False):
        await interaction.response.send_message("❗ Vật phẩm này không thể giao dịch (đã khóa hoặc không phải trang bị).", ephemeral=True)
        return

    market = load_market()
    market.append({
        "seller_id": uid,
        "item": item,
        "price": price
    })
    save_market(market)

    del inventory[index]
    save_players()

    await interaction.response.send_message(f"📦 Đã đăng bán `{item['item_id']}` với giá 💰{price} vàng.", ephemeral=True)

@tree.command(name="market_browse", description="Xem các trang bị đang được bán.")
@app_commands.describe(slot="Lọc theo loại trang bị (vũ khí, giáp, mũ...)")
async def market_browse(interaction: discord.Interaction, slot: str = None):
    market = load_market()
    filtered = []

    for entry in market:
        item_id = entry["item"].get("item_id")
        info = EQUIPMENT_LIBRARY.get(item_id, {})
        if not slot or info.get("slot") == slot:
            filtered.append(entry)

    if not filtered:
        await interaction.response.send_message("❌ Không có vật phẩm phù hợp đang được bán.", ephemeral=True)
        return

    embed = discord.Embed(title="🛒 Chợ Giao Dịch", color=0xFFD700)
    for i, entry in enumerate(filtered[:10]):  # Giới hạn 10 dòng
        item = entry["item"]
        seller = entry["seller_id"]
        price = entry["price"]
        name = item["item_id"]
        rarity = item["rarity"]
        embed.add_field(
            name=f"{i+1}. {name} ({rarity})",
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

    buyer["gold"] -= price
    buyer.setdefault("inventory", []).append(item)

    # Trả vàng cho người bán nếu còn tồn tại
    if seller_id in players:
        players[seller_id]["gold"] += price

    # Xóa khỏi chợ
    del market[index]
    save_market(market)
    save_players()

    await interaction.response.send_message(f"🛒 Bạn đã mua `{item['item_id']}` với giá 💰 {price} vàng.", ephemeral=True)


@tree.command(name="help", description="Xem danh sách lệnh và hướng dẫn chơi")
async def help_command(interaction: discord.Interaction):
    help_text = (
        "📜 **Hướng Dẫn & Danh Sách Lệnh**\n\n"

        "**🔰 Nhân vật**\n"
        "`/register` – Tạo nhân vật mới\n"
        "`/profile` – Xem thông tin nhân vật\n"
        "`/addpoints` – Phân điểm thuộc tính\n"
        "`/inventory` – Xem kho đồ\n"
        "`/chooseclass` – Chuyển nghề\n"

        "**⚔️ Chiến đấu**\n"
        "`/duel` – Tìm và chiến đấu với người chơi khác\n"
        "`/boss` – Chiến boss (nếu có boss xuất hiện)\n"
        "`/useitem` – Dùng vật phẩm trong chiến đấu\n"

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
        "`/passive_list` – Xem các kĩ năng bị động có thể học\n"
        "`/learnpassive` – Học kĩ năng bị động\n"
        "`/passives` – Các kĩ năng bị động đã học\n"

        "**🏪 Chợ Giao Dịch**\n"
        "`/market_sell` – Đăng bán trang bị chưa bị khóa\n"
        "`/market_browse` – Xem danh sách vật phẩm đang rao bán\n"
        "`/market_buy` – Mua một vật phẩm từ chợ\n"

        "**💬 Khác**\n"
        "`/gamble` – Liều thì ăn nhiều\n"
        "`/help` – Xem hướng dẫn sử dụng\n"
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
