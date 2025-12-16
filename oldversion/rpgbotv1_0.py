import os
import discord
from discord import app_commands
from discord.ext import commands

intents = discord.Intents.default()
intents.message_content = True  # để xử lý tin nhắn (nếu bạn cần)
bot = commands.Bot(command_prefix="/", intents=intents)

players = {}

@bot.event
async def on_ready():
    await bot.tree.sync()  # ĐĂNG KÝ SLASH COMMANDS VỚI DISCORD
    print(f"✅ Bot đã đăng nhập với: {bot.user}")

@bot.tree.command(name="register", description="Tạo nhân vật RPG của bạn")
async def register(interaction: discord.Interaction):
    uid = interaction.user.id
    if uid in players:
        await interaction.response.send_message("❗ Bạn đã có nhân vật rồi.", ephemeral=True)
    else:
        players[uid] = {"name": interaction.user.name, "hp": 100, "atk": 20}
        await interaction.response.send_message("✅ Tạo nhân vật thành công!")

@bot.tree.command(name="stats", description="Xem thông tin nhân vật")
async def stats(interaction: discord.Interaction):
    uid = interaction.user.id
    if uid not in players:
        await interaction.response.send_message("❗ Bạn chưa tạo nhân vật.", ephemeral=True)
    else:
        p = players[uid]
        await interaction.response.send_message(f"🧙 {p['name']} - HP: {p['hp']} - ATK: {p['atk']}")

battles = {}  # battle_id: {'p1': id, 'p2': id, 'turn': id, 'hp': {id1: int, id2: int}}

@bot.tree.command(name="battle", description="Thách đấu người chơi khác")
@app_commands.describe(opponent="Người chơi bạn muốn thách đấu")
async def battle(interaction: discord.Interaction, opponent: discord.Member):
    uid = interaction.user.id
    oid = opponent.id

    if uid not in players or oid not in players:
        await interaction.response.send_message("❗ Cả hai người phải có nhân vật trước.", ephemeral=True)
        return

    bid = f"{uid}_{oid}"
    if bid in battles:
        await interaction.response.send_message("⚔️ Trận chiến đã tồn tại!", ephemeral=True)
        return

    battles[bid] = {
        'p1': uid,
        'p2': oid,
        'turn': uid,
        'hp': {
            uid: players[uid]["hp"],
            oid: players[oid]["hp"]
        }
    }

    await interaction.response.send_message(f"⚔️ Trận chiến bắt đầu giữa <@{uid}> và <@{oid}>!\nLượt của <@{uid}>. Dùng lệnh `/attack` để tấn công.")

@bot.tree.command(name="attack", description="Tấn công đối thủ nếu đang trong trận")
async def attack(interaction: discord.Interaction):
    uid = interaction.user.id
    for bid, battle in battles.items():
        if uid in [battle['p1'], battle['p2']]:
            if battle['turn'] != uid:
                await interaction.response.send_message("⏳ Không phải lượt của bạn.", ephemeral=True)
                return
            opponent = battle['p2'] if uid == battle['p1'] else battle['p1']
            damage = players[uid]["atk"]
            battle['hp'][opponent] -= damage
            msg = f"💥 <@{uid}> tấn công <@{opponent}> gây {damage} sát thương!\n"

            if battle['hp'][opponent] <= 0:
                msg += f"💀 <@{opponent}> đã bị đánh bại!\n🏆 <@{uid}> chiến thắng!"
                del battles[bid]
            else:
                battle['turn'] = opponent
                msg += f"Lượt kế tiếp: <@{opponent}>. Dùng `/attack`."

            await interaction.response.send_message(msg)
            return
    await interaction.response.send_message("❌ Bạn không đang trong trận chiến nào.", ephemeral=True)

token = os.getenv("DISCORD_BOT_TOKEN")
if token:
    bot.run(token)
