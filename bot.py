import asyncio, os, secrets, sqlite3, time
from datetime import datetime, timedelta, timezone

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from dotenv import load_dotenv

import card

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
GUILD_ID = os.getenv("GUILD_ID")
CUR = "Xu Đế Chế"
VN = timezone(timedelta(hours=7))  # nhiệm vụ reset lúc 00:00 giờ Việt Nam
CHAT_COOLDOWN = 30                 # giây giữa 2 tin nhắn được tính
Coin = app_commands.Range[int, 0, 1_000_000_000]
Amount = app_commands.Range[int, 1, 1_000_000_000]

db = sqlite3.connect(os.getenv("DB_PATH", "xu_de_che.db"), isolation_level=None)
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS users(g INT, u INT, bal INT DEFAULT 0, streak INT DEFAULT 0,
  last_login TEXT, PRIMARY KEY(g,u));
CREATE TABLE IF NOT EXISTS daily(g INT, u INT, day TEXT, login INT DEFAULT 0, chat INT DEFAULT 0,
  voice INT DEFAULT 0, chat_paid INT DEFAULT 0, voice_paid INT DEFAULT 0, all_paid INT DEFAULT 0,
  PRIMARY KEY(g,u,day));
CREATE TABLE IF NOT EXISTS config(g INT PRIMARY KEY, login_reward INT DEFAULT 100,
  streak_bonus INT DEFAULT 10, streak_max INT DEFAULT 7, chat_target INT DEFAULT 20,
  chat_reward INT DEFAULT 150, voice_target INT DEFAULT 30, voice_reward INT DEFAULT 200,
  all_reward INT DEFAULT 100);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY AUTOINCREMENT, g INT, name TEXT,
  price INT, descr TEXT, role INT, stock INT DEFAULT -1, deleted INT DEFAULT 0);
CREATE TABLE IF NOT EXISTS inventory(g INT, u INT, item INT, qty INT, PRIMARY KEY(g,u,item));
""")

# ---------- Dữ liệu ----------
def today(offset=0):
    return (datetime.now(VN) + timedelta(days=offset)).date().isoformat()

def one(sql, *args):
    return db.execute(sql, args).fetchone()

def config(g):
    db.execute("INSERT OR IGNORE INTO config(g) VALUES(?)", (g,))
    return one("SELECT * FROM config WHERE g=?", g)

def user(g, u):
    db.execute("INSERT OR IGNORE INTO users(g,u) VALUES(?,?)", (g, u))
    return one("SELECT * FROM users WHERE g=? AND u=?", g, u)

def daily(g, u):
    db.execute("INSERT OR IGNORE INTO daily(g,u,day) VALUES(?,?,?)", (g, u, today()))
    return one("SELECT * FROM daily WHERE g=? AND u=? AND day=?", g, u, today())

def add_coins(g, u, amount):
    user(g, u)
    db.execute("UPDATE users SET bal=MAX(0,bal+?) WHERE g=? AND u=?", (amount, g, u))

def check_quests(g, u):
    """Tự động trả thưởng khi đạt mục tiêu (mỗi nhiệm vụ 1 lần/ngày)."""
    c, d = config(g), daily(g, u)
    for q in ("chat", "voice"):
        if not d[f"{q}_paid"] and d[q] >= c[f"{q}_target"]:
            db.execute(f"UPDATE daily SET {q}_paid=1 WHERE g=? AND u=? AND day=?", (g, u, d["day"]))
            add_coins(g, u, c[f"{q}_reward"])
    d = daily(g, u)
    if d["login"] and d["chat_paid"] and d["voice_paid"] and not d["all_paid"]:
        db.execute("UPDATE daily SET all_paid=1 WHERE g=? AND u=? AND day=?", (g, u, d["day"]))
        add_coins(g, u, c["all_reward"])

def progress(g, u, quest):
    daily(g, u)
    db.execute(f"UPDATE daily SET {quest}={quest}+1 WHERE g=? AND u=? AND day=?", (g, u, today()))
    check_quests(g, u)

# ---------- Bot ----------
class Bot(commands.Bot):
    async def setup_hook(self):
        self.add_dynamic_items(TicketButton)
        if GUILD_ID:  # đồng bộ lệnh ngay cho 1 server
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()
        voice_tick.start()

intents = discord.Intents.default()
intents.members = True  # cần bật Server Members Intent trong Developer Portal
bot = Bot(command_prefix=commands.when_mentioned, intents=intents)
last_chat = {}

@bot.event
async def on_message(msg):
    if msg.author.bot or not msg.guild:
        return
    key, now = (msg.guild.id, msg.author.id), time.monotonic()
    if now - last_chat.get(key, -CHAT_COOLDOWN) >= CHAT_COOLDOWN:
        last_chat[key] = now
        progress(*key, "chat")

@tasks.loop(minutes=1)
async def voice_tick():
    for guild in bot.guilds:
        for ch in guild.voice_channels:
            if ch == guild.afk_channel:
                continue
            active = [m for m in ch.members if not m.bot and m.voice
                      and not (m.voice.self_deaf or m.voice.deaf)]
            if len(active) >= 2:  # chống treo phòng một mình
                for m in active:
                    progress(guild.id, m.id, "voice")

@voice_tick.before_loop
async def before_voice():
    await bot.wait_until_ready()

def embed(title, text=""):
    return discord.Embed(title=title, description=text, color=0xD4AF37)

async def reply(i, text, private=True):
    await i.response.send_message(text, ephemeral=private,
                                  allowed_mentions=discord.AllowedMentions.none())

# ---------- Lệnh thành viên ----------
@bot.tree.command(description="Xem số dư")
@app_commands.guild_only()
async def sodu(i: discord.Interaction, thanhvien: discord.Member = None):
    m = thanhvien or i.user
    await reply(i, f"💰 {m.mention} có **{user(i.guild_id, m.id)['bal']:,} {CUR}**", False)

@bot.tree.command(description="Điểm danh nhận thưởng hằng ngày")
@app_commands.guild_only()
async def diemdanh(i: discord.Interaction):
    g, u = i.guild_id, i.user.id
    if daily(g, u)["login"]:
        return await reply(i, "Hôm nay bạn đã điểm danh rồi.")
    c, row = config(g), user(g, u)
    streak = row["streak"] + 1 if row["last_login"] == today(-1) else 1
    gain = c["login_reward"] + c["streak_bonus"] * (min(streak, c["streak_max"]) - 1)
    db.execute("UPDATE daily SET login=1 WHERE g=? AND u=? AND day=?", (g, u, today()))
    db.execute("UPDATE users SET streak=?, last_login=? WHERE g=? AND u=?", (streak, today(), g, u))
    add_coins(g, u, gain)
    check_quests(g, u)
    await reply(i, f"✅ {i.user.mention} nhận **{gain:,} {CUR}** · chuỗi {streak} ngày 🔥", False)

@bot.tree.command(description="Xem nhiệm vụ hôm nay")
@app_commands.guild_only()
async def nhiemvu(i: discord.Interaction):
    g, u = i.guild_id, i.user.id
    check_quests(g, u)
    c, d = config(g), daily(g, u)
    mark = lambda done: "✅" if done else "⬜"
    lines = [
        f"{mark(d['login'])} Điểm danh (`/diemdanh`): {c['login_reward']:,} xu + thưởng chuỗi",
        f"{mark(d['chat_paid'])} Chat {min(d['chat'], c['chat_target'])}/{c['chat_target']} tin: {c['chat_reward']:,} xu",
        f"{mark(d['voice_paid'])} Voice {min(d['voice'], c['voice_target'])}/{c['voice_target']} phút: {c['voice_reward']:,} xu",
        f"{mark(d['all_paid'])} Hoàn thành cả 3: {c['all_reward']:,} xu",
    ]
    e = embed("📜 Nhiệm vụ hằng ngày", "\n".join(lines))
    e.set_footer(text=f"Tự nhận thưởng · reset 00:00 giờ VN · chat tính mỗi {CHAT_COOLDOWN}s · voice cần từ 2 người")
    await i.response.send_message(embed=e, ephemeral=True, delete_after=30)

@bot.tree.command(description="Chuyển xu cho người khác")
@app_commands.guild_only()
async def chuyen(i: discord.Interaction, nguoinhan: discord.Member, soxu: Amount):
    if nguoinhan.bot or nguoinhan.id == i.user.id:
        return await reply(i, "Người nhận không hợp lệ.")
    if user(i.guild_id, i.user.id)["bal"] < soxu:
        return await reply(i, f"Bạn không đủ {CUR}.")
    add_coins(i.guild_id, i.user.id, -soxu)
    add_coins(i.guild_id, nguoinhan.id, soxu)
    await reply(i, f"💸 {i.user.mention} chuyển **{soxu:,} {CUR}** cho {nguoinhan.mention}", False)

@bot.tree.command(description="Bảng xếp hạng giàu nhất")
@app_commands.guild_only()
async def bxh(i: discord.Interaction):
    rows = db.execute("SELECT u,bal FROM users WHERE g=? ORDER BY bal DESC LIMIT 10", (i.guild_id,)).fetchall()
    text = "\n".join(f"**{n}.** <@{r['u']}>: {r['bal']:,}" for n, r in enumerate(rows, 1))
    await i.response.send_message(embed=embed(f"🏆 BXH {CUR}", text or "Chưa có ai."))

# ---------- Cửa hàng ----------
def get_item(g, item_id):
    return one("SELECT * FROM items WHERE g=? AND id=? AND deleted=0", g, item_id)

async def item_choices(i: discord.Interaction, current: str):
    rows = db.execute("SELECT id,name,price FROM items WHERE g=? AND deleted=0", (i.guild_id,)).fetchall()
    return [app_commands.Choice(name=f"{r['name']} ({r['price']:,} xu)", value=r["id"])
            for r in rows if current.lower() in r["name"].lower()][:25]

def risky(role):
    p = role.permissions
    return (role.managed or role.is_default() or p.administrator or p.manage_guild or p.manage_roles
            or p.manage_channels or p.manage_webhooks or p.manage_messages or p.kick_members
            or p.ban_members or p.moderate_members or p.mention_everyone)

@bot.tree.command(description="Xem cửa hàng")
@app_commands.guild_only()
async def shop(i: discord.Interaction):
    e = embed("🏪 Cửa hàng Đế Chế", "Mua bằng `/mua`")
    for r in db.execute("SELECT * FROM items WHERE g=? AND deleted=0 LIMIT 25", (i.guild_id,)):
        extra = f"\nRole: <@&{r['role']}>" if r["role"] else ""
        stock = "∞" if r["stock"] < 0 else r["stock"]
        e.add_field(name=f"#{r['id']} · {r['name']}: {r['price']:,} xu",
                    value=f"{r['descr'] or '-'}\nCòn: {stock}{extra}", inline=False)
    await i.response.send_message(embed=e)

@bot.tree.command(description="Mua vật phẩm")
@app_commands.guild_only()
@app_commands.autocomplete(vatpham=item_choices)
async def mua(i: discord.Interaction, vatpham: int):
    g, u = i.guild_id, i.user.id
    it = get_item(g, vatpham)
    if not it:
        return await reply(i, "Không tìm thấy vật phẩm.")
    if it["stock"] == 0:
        return await reply(i, "Vật phẩm đã hết hàng.")
    if user(g, u)["bal"] < it["price"]:
        return await reply(i, f"Bạn không đủ {CUR}.")
    role = None
    if it["role"]:
        role = i.guild.get_role(it["role"])
        if not role or risky(role) or role >= i.guild.me.top_role or not i.guild.me.guild_permissions.manage_roles:
            return await reply(i, "Bot không thể cấp role này, hãy báo quản trị viên.")
        if role in i.user.roles:
            return await reply(i, "Bạn đã có role này.")
    await i.response.defer(ephemeral=True)
    # Kiểm tra lại sau await rồi trừ tiền liền một mạch, tránh mua trùng
    it = get_item(g, vatpham)
    owned = one("SELECT qty FROM inventory WHERE g=? AND u=? AND item=?", g, u, vatpham)
    if not it or it["stock"] == 0 or user(g, u)["bal"] < it["price"] or (role and owned and role in i.user.roles):
        return await i.followup.send("Giao dịch không còn hợp lệ, thử lại nhé.")
    def apply(sign):
        add_coins(g, u, -sign * it["price"])
        db.execute("UPDATE items SET stock=stock-? WHERE id=? AND stock>=0", (sign, vatpham))
        db.execute("INSERT INTO inventory VALUES(?,?,?,?) ON CONFLICT(g,u,item) DO UPDATE SET qty=qty+?",
                   (g, u, vatpham, sign, sign))
    apply(1)
    if role:
        try:
            await i.user.add_roles(role, reason="Mua ở cửa hàng")
        except discord.HTTPException:
            apply(-1)
            return await i.followup.send("Không cấp được role, đã hoàn tiền.")
    await i.followup.send(f"🛒 Đã mua **{it['name']}** với giá {it['price']:,} xu.")

@bot.tree.command(description="Xem túi đồ")
@app_commands.guild_only()
async def tuido(i: discord.Interaction):
    rows = db.execute("""SELECT name,qty FROM inventory v JOIN items t ON t.id=v.item
                         WHERE v.g=? AND v.u=? AND qty>0 LIMIT 40""", (i.guild_id, i.user.id)).fetchall()
    await reply(i, "🎒 " + ("\n".join(f"{r['name']} ×{r['qty']}" for r in rows) or "Túi đồ trống."))

# ---------- Quản trị ----------
admin = dict(guild_only=True, default_permissions=discord.Permissions(manage_guild=True))
qlshop = app_commands.Group(name="quanlyshop", description="Chỉnh sửa cửa hàng", **admin)
caidat = app_commands.Group(name="caidat", description="Cài đặt nhiệm vụ", **admin)

def role_error(i, role):
    if role and (risky(role) or (i.user.id != i.guild.owner_id and role >= i.user.top_role)):
        return "Không thể bán role có quyền quản trị, role hệ thống hoặc role từ cấp của bạn trở lên."

@qlshop.command(description="Thêm vật phẩm")
async def them(i: discord.Interaction, ten: app_commands.Range[str, 1, 50], gia: Amount,
               mota: app_commands.Range[str, 1, 100] = "", role: discord.Role = None,
               soluong: app_commands.Range[int, -1, 1_000_000] = -1):
    if err := role_error(i, role):
        return await reply(i, err)
    if one("SELECT COUNT(*) n FROM items WHERE g=? AND deleted=0", i.guild_id)["n"] >= 25:
        return await reply(i, "Cửa hàng tối đa 25 vật phẩm.")
    cur = db.execute("INSERT INTO items(g,name,price,descr,role,stock) VALUES(?,?,?,?,?,?)",
                     (i.guild_id, ten, gia, mota, role.id if role else None, soluong))
    await reply(i, f"Đã thêm #{cur.lastrowid} **{ten}**.")

@qlshop.command(description="Sửa vật phẩm (chỉ điền mục cần đổi)")
@app_commands.autocomplete(vatpham=item_choices)
async def sua(i: discord.Interaction, vatpham: int, ten: app_commands.Range[str, 1, 50] = None,
              gia: Amount = None, mota: app_commands.Range[str, 1, 100] = None,
              role: discord.Role = None, soluong: app_commands.Range[int, -1, 1_000_000] = None):
    if not get_item(i.guild_id, vatpham):
        return await reply(i, "Không tìm thấy vật phẩm.")
    if err := role_error(i, role):
        return await reply(i, err)
    changes = {"name": ten, "price": gia, "descr": mota, "role": role.id if role else None, "stock": soluong}
    for column, value in changes.items():
        if value is not None:
            db.execute(f"UPDATE items SET {column}=? WHERE id=?", (value, vatpham))
    await reply(i, "Đã cập nhật.")

@qlshop.command(description="Xóa vật phẩm")
@app_commands.autocomplete(vatpham=item_choices)
async def xoa(i: discord.Interaction, vatpham: int):
    n = db.execute("UPDATE items SET deleted=1 WHERE g=? AND id=?", (i.guild_id, vatpham)).rowcount
    await reply(i, "Đã xóa." if n else "Không tìm thấy vật phẩm.")

@caidat.command(name="nhiemvu", description="Chỉnh thưởng và mục tiêu nhiệm vụ")
@app_commands.choices(loai=[app_commands.Choice(name=n, value=v) for n, v in
    [("Đăng nhập", "login"), ("Chat", "chat"), ("Voice", "voice"), ("Hoàn thành cả 3", "all")]])
async def set_quest(i: discord.Interaction, loai: app_commands.Choice[str], thuong: Coin,
                    muctieu: app_commands.Range[int, 1, 1440] = None):
    config(i.guild_id)
    db.execute(f"UPDATE config SET {loai.value}_reward=? WHERE g=?", (thuong, i.guild_id))
    if muctieu and loai.value in ("chat", "voice"):
        db.execute(f"UPDATE config SET {loai.value}_target=? WHERE g=?", (muctieu, i.guild_id))
    await reply(i, f"Đã cập nhật nhiệm vụ **{loai.name}**.")

@caidat.command(name="chuoi", description="Thưởng thêm mỗi ngày điểm danh liên tiếp")
async def set_streak(i: discord.Interaction, thuongthem: Coin, toida: app_commands.Range[int, 1, 365]):
    config(i.guild_id)
    db.execute("UPDATE config SET streak_bonus=?, streak_max=? WHERE g=?", (thuongthem, toida, i.guild_id))
    await reply(i, f"Mỗi ngày liên tiếp +{thuongthem:,} xu, tính tối đa {toida} ngày.")

@caidat.command(name="xem", description="Xem cài đặt hiện tại")
async def show_config(i: discord.Interaction):
    c = config(i.guild_id)
    await reply(i, "\n".join(f"`{k}`: {c[k]:,}" for k in c.keys() if k != "g"))

@bot.tree.command(description="Thưởng (hoặc trừ, nếu số âm) xu cho thành viên hoặc cả vai trò")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
async def thuong(i: discord.Interaction, soxu: app_commands.Range[int, -1_000_000_000, 1_000_000_000],
                 thanhvien: discord.Member = None, vaitro: discord.Role = None,
                 lydo: app_commands.Range[str, 1, 200] = "Không ghi"):
    if (thanhvien is None) == (vaitro is None):
        return await reply(i, "Hãy chọn đúng một mục: thanhvien hoặc vaitro.")
    await i.response.defer()
    if vaitro:
        if not i.guild.chunked:
            await i.guild.chunk()  # tải đủ danh sách thành viên
        targets = [m for m in vaitro.members if not m.bot]
    else:
        targets = [thanhvien]
    if not targets:
        return await i.followup.send("Vai trò này chưa có thành viên nào.")
    for m in targets:
        add_coins(i.guild_id, m.id, soxu)
    who = f"{len(targets)} người có vai trò {vaitro.mention}, mỗi người" if vaitro else thanhvien.mention
    await i.followup.send(f"🎁 {who}: **{soxu:+,} {CUR}** · Lý do: {lydo}",
                          allowed_mentions=discord.AllowedMentions.none())

# ---------- Ticket ----------
db.executescript("""
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY AUTOINCREMENT, g INT, u INT, content TEXT,
  status TEXT DEFAULT 'open');
CREATE TABLE IF NOT EXISTS ticket_config(g INT PRIMARY KEY, role INT);
CREATE TABLE IF NOT EXISTS ticket_channel(g INT PRIMARY KEY, channel INT);
""")

async def get_member(guild, user_id):
    try:
        return guild.get_member(user_id) or await guild.fetch_member(user_id)
    except discord.HTTPException:
        return None

def is_manager(member):
    row = one("SELECT role FROM ticket_config WHERE g=?", member.guild.id)
    return member.guild_permissions.manage_guild or bool(row and member.get_role(row["role"]))

async def send_dm(target, **kwargs):
    try:
        await target.send(**kwargs)
        return True
    except discord.HTTPException:  # người nhận chặn DM
        return False

async def resolve_ticket(i, ticket_id, status, reason=""):
    t = one("SELECT * FROM tickets WHERE id=?", ticket_id)
    guild = bot.get_guild(t["g"]) if t else None
    member = await get_member(guild, i.user.id) if guild else None
    if not member or (i.guild_id and i.guild_id != t["g"]) or not is_manager(member):
        return await i.followup.send("Không tìm thấy ticket hoặc bạn không có quyền xử lý.", ephemeral=True)
    done = db.execute("UPDATE tickets SET status=? WHERE id=? AND status='open'", (status, ticket_id)).rowcount
    if not done:
        return await i.followup.send("Ticket này đã được xử lý rồi.", ephemeral=True)
    label = "✅ được xác nhận" if status == "ok" else "❌ bị hủy"
    e = embed(f"Ticket #{ticket_id} đã {label}", t["content"])
    e.add_field(name="Máy chủ", value=guild.name)
    e.add_field(name="Người xử lý", value=member.display_name)
    if reason:
        e.add_field(name="Lý do", value=reason, inline=False)
    author = await get_member(guild, t["u"])
    sent = author and await send_dm(author, embed=e)
    note = "Đã DM người tạo." if sent else "Không DM được người tạo."
    await i.followup.send(f"Ticket #{ticket_id} đã {label}. {note}", ephemeral=True)
    return True

class TicketButton(discord.ui.DynamicItem[discord.ui.Button], template=r"ticket:(?P<status>ok|cancel):(?P<id>\d+)"):
    """Nút vẫn hoạt động sau khi bot khởi động lại."""
    def __init__(self, status, ticket_id):
        self.status, self.ticket_id = status, ticket_id
        super().__init__(discord.ui.Button(
            label="Xác nhận" if status == "ok" else "Hủy",
            style=discord.ButtonStyle.success if status == "ok" else discord.ButtonStyle.danger,
            custom_id=f"ticket:{status}:{ticket_id}"))

    @classmethod
    async def from_custom_id(cls, i, item, match):
        return cls(match["status"], int(match["id"]))

    async def callback(self, i):
        await i.response.defer()
        if await resolve_ticket(i, self.ticket_id, self.status):
            await i.edit_original_response(view=None)

@bot.tree.command(description="Gửi ticket đến ban quản lý")
@app_commands.guild_only()
async def ticket(i: discord.Interaction, noidung: app_commands.Range[str, 1, 1000]):
    g, u = i.guild_id, i.user.id
    if one("SELECT COUNT(*) n FROM tickets WHERE g=? AND u=? AND status='open'", g, u)["n"] >= 3:
        return await reply(i, "Bạn đang có 3 ticket chờ xử lý, hãy đợi nhé.")
    row = one("SELECT channel FROM ticket_channel WHERE g=?", g)
    channel = i.guild.get_channel(row["channel"]) if row else None
    if not channel:
        return await reply(i, "Chưa có kênh ticket, hãy nhờ quản trị viên chạy /caidat ticket.")
    tid = db.execute("INSERT INTO tickets(g,u,content) VALUES(?,?,?)", (g, u, noidung)).lastrowid
    await i.response.defer(ephemeral=True)
    e = embed(f"🎫 Ticket mới #{tid}", noidung)
    e.add_field(name="Người gửi", value=f"{i.user.mention} ({i.user})")
    view = discord.ui.View(timeout=None)
    view.add_item(TicketButton("ok", tid))
    view.add_item(TicketButton("cancel", tid))
    try:
        await channel.send(embed=e, view=view)
    except discord.HTTPException:
        db.execute("DELETE FROM tickets WHERE id=?", (tid,))
        return await i.followup.send("Bot không gửi được vào kênh ticket, hãy báo quản trị viên.", ephemeral=True)
    await i.followup.send(f"🎫 Đã gửi ticket #{tid}. Bạn sẽ nhận DM khi có kết quả.", ephemeral=True)

async def ticket_choices(i: discord.Interaction, current: str):
    if not is_manager(i.user):
        return []
    rows = db.execute("SELECT id,content FROM tickets WHERE g=? AND status='open'", (i.guild_id,)).fetchall()
    return [app_commands.Choice(name=f"#{r['id']}: {r['content']}"[:100], value=r["id"])
            for r in rows if current.lower() in f"#{r['id']} {r['content']}".lower()][:25]

@bot.tree.command(description="(Quản lý) Xác nhận hoặc hủy ticket")
@app_commands.guild_only()
@app_commands.autocomplete(ma=ticket_choices)
@app_commands.choices(hanhdong=[app_commands.Choice(name="Xác nhận", value="ok"),
                                app_commands.Choice(name="Hủy", value="cancel")])
async def xulyticket(i: discord.Interaction, ma: int, hanhdong: app_commands.Choice[str],
                     lydo: app_commands.Range[str, 1, 500] = ""):
    await i.response.defer(ephemeral=True)
    await resolve_ticket(i, ma, hanhdong.value, lydo)

@caidat.command(name="ticket", description="Chọn kênh nhận ticket và vai trò xử lý")
async def set_ticket(i: discord.Interaction, kenh: discord.TextChannel, vaitro: discord.Role = None):
    if vaitro and vaitro.is_default():
        return await reply(i, "Không thể chọn @everyone.")
    p = kenh.permissions_for(i.guild.me)
    if not (p.view_channel and p.send_messages and p.embed_links):
        return await reply(i, "Bot cần quyền Xem kênh, Gửi tin nhắn và Nhúng liên kết ở kênh đó.")
    db.execute("INSERT OR REPLACE INTO ticket_channel VALUES(?,?)", (i.guild_id, kenh.id))
    if vaitro:
        db.execute("INSERT OR REPLACE INTO ticket_config VALUES(?,?)", (i.guild_id, vaitro.id))
    await reply(i, f"Ticket sẽ được gửi vào {kenh.mention}." + (f" Vai trò xử lý: {vaitro.mention}" if vaitro else ""))

# ---------- Cá cược ----------
db.execute("CREATE TABLE IF NOT EXISTS bet_config(g INT PRIMARY KEY, low INT, high INT)")
RACE_PAYOUT = 7       # thắng đua ngựa: nhận lại x7 tiền cược (xác suất 1/8)
ROULETTE_PAYOUT = 5   # sống sót cò quay: nhận lại x5 tiền cược (xác suất 1/6)
TRACK = 12
playing = set()       # mỗi người chỉ chơi 1 ván cùng lúc

def bet_limits(g):
    row = one("SELECT low,high FROM bet_config WHERE g=?", g)
    return (row["low"], row["high"]) if row else (10, 10_000)

async def take_bet(i, amount):
    """Kiểm tra và trừ tiền cược (không có await giữa hai bước)."""
    g, u = i.guild_id, i.user.id
    low, high = bet_limits(g)
    error = None
    if (g, u) in playing:
        error = "Bạn đang có một ván chưa xong."
    elif not low <= amount <= high:
        error = f"Mức cược từ {low:,} đến {high:,} xu."
    elif user(g, u)["bal"] < amount:
        error = f"Bạn không đủ {CUR}."
    if error:
        await reply(i, error)
        return False
    add_coins(g, u, -amount)
    playing.add((g, u))
    return True

def race_frames(winner):
    pos = [0] * 8
    for step in range(1, 6):
        for h in range(8):
            if h == winner:
                pos[h] = TRACK * step // 5
            else:
                pos[h] = min(TRACK - 1, pos[h] + secrets.randbelow(4))
        yield "\n".join(f"`{h + 1}` {'·' * (TRACK - p)}🐎{'·' * p}" for h, p in enumerate(pos))

@bot.tree.command(description="Đua ngựa: chọn 1 trong 8 con, thắng nhận x7")
@app_commands.guild_only()
async def duangua(i: discord.Interaction, ngua: app_commands.Range[int, 1, 8], tiencuoc: Amount):
    if not await take_bet(i, tiencuoc):
        return
    winner = secrets.randbelow(8)
    prize = tiencuoc * RACE_PAYOUT if winner == ngua - 1 else 0
    title = f"🏇 Bạn cược {tiencuoc:,} xu vào ngựa số {ngua}"
    try:
        await i.response.send_message(embed=embed(title, "🏁 Chuẩn bị xuất phát..."))
        for frame in race_frames(winner):
            await asyncio.sleep(1)
            await i.edit_original_response(embed=embed(title, "🏁 đích ở bên trái\n" + frame))
    finally:  # luôn trả thưởng dù lỗi hiển thị
        add_coins(i.guild_id, i.user.id, prize)
        playing.discard((i.guild_id, i.user.id))
    result = f"🎉 Thắng! Nhận **{prize:,} xu**" if prize else f"💸 Thua **{tiencuoc:,} xu**"
    await i.followup.send(f"{i.user.mention} · Ngựa số **{winner + 1}** về nhất. {result}")

@bot.tree.command(description="Cò quay Nga: 5/6 mất xu, 1/6 thắng x5")
@app_commands.guild_only()
async def coquay(i: discord.Interaction, tiencuoc: Amount):
    if not await take_bet(i, tiencuoc):
        return
    prize = tiencuoc * ROULETTE_PAYOUT if secrets.randbelow(6) == 0 else 0
    try:
        await i.response.send_message("🔫 Ổ đạn đang quay...")
        await asyncio.sleep(2)
    finally:
        add_coins(i.guild_id, i.user.id, prize)
        playing.discard((i.guild_id, i.user.id))
    result = (f"😮‍💨 *Cạch!* Đạn không nổ, {i.user.mention} nhận **{prize:,} xu**" if prize
              else f"💥 *Đoàng!* {i.user.mention} mất **{tiencuoc:,} xu**")
    await i.edit_original_response(content=result)

# ---------- Poker (5 lá, đổi bài 1 lần) ----------
RANKS = "23456789TJQKA"
SUITS = "♠♥♦♣"

def show_card(c):
    return ("10" if c[0] == "T" else c[0]) + c[1]

def evaluate(hand):
    """Trả về (tên bài, hệ số nhận lại tính cả tiền cược)."""
    values = sorted(RANKS.index(c[0]) for c in hand)
    counts = sorted((values.count(v) for v in set(values)), reverse=True)
    flush = len({c[1] for c in hand}) == 1
    straight = len(set(values)) == 5 and (values[4] - values[0] == 4 or values == [0, 1, 2, 3, 12])
    if straight and flush:
        return ("Thùng phá sảnh hoàng gia", 250) if values[0] == 8 else ("Thùng phá sảnh", 50)
    if counts[0] == 4:
        return "Tứ quý", 25
    if counts == [3, 2]:
        return "Cù lũ", 9
    if flush:
        return "Thùng", 6
    if straight:
        return "Sảnh", 4
    if counts[0] == 3:
        return "Sám cô", 3
    if counts == [2, 2, 1]:
        return "Thú", 2
    if any(values.count(v) == 2 for v in range(9, 13)):  # đôi J, Q, K, A
        return "Đôi J trở lên", 1
    return "Không có gì", 0

class PokerView(discord.ui.View):
    def __init__(self, origin, bet):
        super().__init__(timeout=60)
        self.origin, self.bet, self.done = origin, bet, False
        self.deck = [r + s for r in RANKS for s in SUITS]
        secrets.SystemRandom().shuffle(self.deck)
        self.hand = [self.deck.pop() for _ in range(5)]
        self.held = [False] * 5
        for n in range(5):
            button = discord.ui.Button(label=show_card(self.hand[n]), row=0)
            button.callback = self.toggle(n, button)
            self.add_item(button)
        draw = discord.ui.Button(label="Đổi bài", style=discord.ButtonStyle.primary, row=1)
        draw.callback = self.draw
        self.add_item(draw)

    async def interaction_check(self, i):
        if i.user.id != self.origin.user.id:
            await reply(i, "Đây không phải ván của bạn.")
            return False
        return True

    def toggle(self, n, button):
        async def callback(i):
            self.held[n] = not self.held[n]
            button.style = discord.ButtonStyle.success if self.held[n] else discord.ButtonStyle.secondary
            await i.response.edit_message(view=self)
        return callback

    def finish(self):
        """Đổi các lá không giữ và trả thưởng, chỉ chạy 1 lần."""
        if self.done:
            return None
        self.done = True
        self.stop()
        self.hand = [c if keep else self.deck.pop() for c, keep in zip(self.hand, self.held)]
        name, multi = evaluate(self.hand)
        prize = self.bet * multi
        add_coins(self.origin.guild_id, self.origin.user.id, prize)
        playing.discard((self.origin.guild_id, self.origin.user.id))
        cards = "  ".join(show_card(c) for c in self.hand)
        return (f"🃏 {self.origin.user.mention}: **{cards}**\n**{name}** · "
                f"cược {self.bet:,}, nhận lại **{prize:,} xu**")

    async def draw(self, i):
        if text := self.finish():
            await i.response.edit_message(content=text, view=None)

    async def on_timeout(self):
        if text := self.finish():
            await self.origin.edit_original_response(content=text + "\n⏱️ Hết giờ, tự đổi bài.", view=None)

@bot.tree.command(description="Video Poker: chọn lá muốn giữ rồi đổi bài")
@app_commands.guild_only()
async def poker(i: discord.Interaction, tiencuoc: Amount):
    if not await take_bet(i, tiencuoc):
        return
    view = PokerView(i, tiencuoc)
    try:
        await i.response.send_message(
            f"🃏 {i.user.mention} cược **{tiencuoc:,} xu**. Bấm các lá muốn **giữ** (xanh), rồi bấm **Đổi bài** (60s).\n"
            "-# Nhận lại: đôi J+ ×1 · thú ×2 · sám ×3 · sảnh ×4 · thùng ×6 · cù lũ ×9 · tứ quý ×25 · TPS ×50 · hoàng gia ×250",
            view=view)
    except discord.HTTPException:  # không gửi được: hoàn tiền
        view.done = True
        view.stop()
        add_coins(i.guild_id, i.user.id, tiencuoc)
        playing.discard((i.guild_id, i.user.id))

@caidat.command(name="cuoc", description="Giới hạn mức cược")
async def set_bet(i: discord.Interaction, toithieu: Amount, toida: Amount):
    if toithieu > toida:
        return await reply(i, "Mức tối thiểu phải nhỏ hơn hoặc bằng tối đa.")
    db.execute("INSERT OR REPLACE INTO bet_config VALUES(?,?,?)", (i.guild_id, toithieu, toida))
    await reply(i, f"Mức cược: {toithieu:,} đến {toida:,} xu.")

# ---------- Thẻ thành viên ----------
db.execute("CREATE TABLE IF NOT EXISTS card_ids(u INT PRIMARY KEY, number TEXT UNIQUE)")

def card_number(u, create=False):
    """Số thẻ cố định của tài khoản: 36727 + 7 số ngẫu nhiên."""
    while True:
        row = one("SELECT number FROM card_ids WHERE u=?", u)
        if row or not create:
            return row["number"] if row else None
        # trùng số của người khác thì bị bỏ qua, vòng lặp sẽ bốc số mới
        db.execute("INSERT OR IGNORE INTO card_ids VALUES(?,?)",
                   (u, f"36727{secrets.randbelow(10**7):07d}"))

@bot.tree.command(name="id", description="Xem số ID trên thẻ của bạn")
@app_commands.guild_only()
async def show_id(i: discord.Interaction):
    number = card_number(i.user.id)
    if number:
        await reply(i, f"🪪 Số ID của bạn: **{number}**")
    else:
        await reply(i, "Bạn chưa có ID. Hãy dùng `/the` để tạo thẻ và nhận ID.")

async def role_icon(role):
    """Ảnh của vai trò: ảnh tải lên, hoặc emoji (lấy ảnh Twemoji)."""
    icon = role.display_icon
    if not icon:
        return None
    try:
        if not isinstance(icon, str):
            return await icon.with_size(256).read()
        points = [f"{ord(c):x}" for c in icon if ord(c) != 0xFE0F or "\u200d" in icon]
        url = f"https://cdn.jsdelivr.net/gh/jdecked/twemoji@15.1.0/assets/72x72/{'-'.join(points)}.png"
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
            async with session.get(url) as res:
                return await res.read() if res.status == 200 else None
    except Exception:
        return None

@bot.tree.command(name="the", description="Tạo thẻ căn cước thành viên")
@app_commands.guild_only()
async def member_card(i: discord.Interaction, thanhvien: discord.Member = None):
    await i.response.defer()
    m = thanhvien or i.user
    roles = [r for r in reversed(m.roles) if not r.is_default()]  # cao nhất trước
    rows = [(r.name, r.color.to_rgb() if r.color.value else (150, 140, 120), await role_icon(r))
            for r in roles[:8]]
    rank = None
    for n, r in enumerate(roles):  # vai trò cao nhất có ảnh = rank
        if r.display_icon:
            data = rows[n][2] if n < len(rows) else await role_icon(r)
            if data:
                rank = (r.name, data)
                break
    try:
        avatar = await m.display_avatar.replace(size=256, static_format="png").read()
    except discord.HTTPException:
        avatar = b""
    date = lambda d: d.astimezone(VN).strftime("%d/%m/%Y") if d else "Không rõ"
    fields = [("Số thẻ (ID)", card_number(m.id, create=m.id == i.user.id) or "Chưa cấp"), ("Ngày gia nhập", date(m.joined_at)),
              ("Tạo tài khoản", date(m.created_at)), ("Tài sản", f"{user(i.guild_id, m.id)['bal']:,} xu")]
    image = await asyncio.to_thread(card.render, i.guild.name, m.display_name, avatar,
                                    fields, rows, max(0, len(roles) - 8), rank)
    await i.followup.send(file=discord.File(image, filename="the-thanh-vien.png"))

bot.tree.add_command(qlshop)
bot.tree.add_command(caidat)

if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Thiếu DISCORD_TOKEN trong file .env")
    bot.run(TOKEN)
