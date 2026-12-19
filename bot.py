import discord
from discord.ext import commands, tasks
from discord import ui, app_commands
import aiohttp
import asyncio
import datetime
import io
import json
import os
import html

TOKEN = os.getenv("TOKEN")
CONFIG_FILE = "config.json"

DEFAULT_CONFIG = {
    "register_role_id": 1580992806028050472,
    "ticket_category_id": 1574390245103771708,
    "log_channel_id": 1571849882229276772,
    "ban_channel_id": 1576243031160397944,
    "auto_close_hours": 1,
    "ticket_counter": 0,
    "staff_role_ids": [
        1571844584567210014,
        1571842867670945874,
        1571844398105235466,
        1573708262686073003,
        1582317234582458388
    ],
    "blocked_role_ids": [
        1573696347578699826,
        1576595531080278156
    ]
}

def load_config():
    if not os.path.exists(CONFIG_FILE):
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_config(data):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

config = load_config()

intents = discord.Intents.default()
intents.members = False
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

async def check_roblox_user(username: str):
    domain = "roblox" + ".com"
    url = f"https://users.{domain}/v1/usernames/users"
    payload = {"usernames": [username], "excludeBannedUsers": False}
    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload) as response:
            if response.status == 200:
                data = await response.json()
                if data.get("data") and len(data["data"]) > 0:
                    user_info = data["data"][0]
                    user_id = user_info["id"]
                    thumb_url = f"https://thumbnails.{domain}/v1/users/avatar-headshot?userIds={user_id}&size=150x150&format=Png&isCircular=false"
                    async with session.get(thumb_url) as thumb_res:
                        avatar_url = None
                        if thumb_res.status == 200:
                            thumb_data = await thumb_res.json()
                            if thumb_data.get("data"):
                                avatar_url = thumb_data["data"][0].get("imageUrl")
                    user_info["avatar_url"] = avatar_url
                    return user_info
    return None

class RegisterModal(ui.Modal, title="📋 แบบฟอร์มลงทะเบียนสมาชิก"):
    roblox_username = ui.TextInput(label="ชื่อผู้ใช้งาน Roblox (Username)", placeholder="กรอกชื่อ ID เกมของคุณ (ห้ามใช้ Display Name)", required=True, min_length=3, max_length=20)
    nickname = ui.TextInput(label="ชื่อเล่นของคุณ (สำหรับเรียกในดิสคอร์ด)", placeholder="เช่น บีม, นนท์, ต้น", required=True, max_length=15)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        username_input = self.roblox_username.value.strip()
        nick_input = self.nickname.value.strip()
        roblox_data = await check_roblox_user(username_input)

        if roblox_data:
            role = interaction.guild.get_role(config["register_role_id"])
            if not role:
                await interaction.followup.send("❌ ไม่พบยศที่ตั้งค่าไว้ กรุณาแจ้งแอดมิน", ephemeral=True)
                return
            try:
                await interaction.user.add_roles(role)
                try:
                    new_nick = f"{nick_input} ({roblox_data['name']})"
                    await interaction.user.edit(nick=new_nick[:32])
                except discord.Forbidden:
                    pass
                domain = "roblox" + ".com"
                profile_link = f"https://www.{domain}/users/{roblox_data['id']}/profile"
                embed = discord.Embed(
                    title="✅ ลงทะเบียนสำเร็จ!",
                    description=f"**ชื่อเล่น:** {nick_input}\n**บัญชี Roblox:** `{roblox_data['name']}` (ID: `{roblox_data['id']}`)\n**ลิงก์โปรไฟล์:** [คลิกดูตัวละคร]({profile_link})\n\nคุณได้รับยศ **{role.name}** เรียบร้อยแล้ว ยินดีต้อนรับครับ!",
                    color=discord.Color.green()
                )
                if roblox_data.get("avatar_url"):
                    embed.set_thumbnail(url=roblox_data["avatar_url"])
                await interaction.followup.send(embed=embed, ephemeral=True)
            except discord.Forbidden:
                await interaction.followup.send("❌ บอทไม่มีสิทธิ์แจกยศนี้ (แอดมินต้องลากยศบอทให้สูงกว่ายศที่จะแจก)", ephemeral=True)
        else:
            await interaction.followup.send(f"❌ **ลงทะเบียนไม่ผ่าน: ไม่พบบัญชีชื่อ `{username_input}` ใน Roblox**\nกรุณากดปุ่มสมัครใหม่อีกครั้ง และตรวจสอบตัวสะกดให้ถูกต้อง", ephemeral=True)

class RegisterButtonView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="📝 กดปุ่มเพื่อสมัครสมาชิก", style=discord.ButtonStyle.success, custom_id="open_register_modal")
    async def register_button(self, interaction: discord.Interaction, button: ui.Button):
        await interaction.response.send_modal(RegisterModal())

async def close_and_delete_ticket(channel: discord.TextChannel, reason: str):
    log_channel = bot.get_channel(config["log_channel_id"])
    if log_channel:
        html_rows = []
        saved_files = []
        msg_count = 0

        async for msg in channel.history(limit=None, oldest_first=True):
            msg_count += 1
            time_str = msg.created_at.strftime("%Y-%m-%d %H:%M:%S")
            author_name = html.escape(msg.author.display_name)
            content_html = html.escape(msg.content).replace("\n", "<br>") if msg.content else ""

            attachments_html = ""
            for att in msg.attachments:
                att_url = html.escape(att.url)
                att_name = html.escape(att.filename)
                if att.content_type and att.content_type.startswith("image/"):
                    attachments_html += f'<div class="att"><a href="{att_url}" target="_blank"><img src="{att_url}" alt="{att_name}"></a></div>'
                elif att.content_type and att.content_type.startswith("video/"):
                    attachments_html += f'<div class="att"><video controls src="{att_url}"></video><br><a href="{att_url}" target="_blank">📎 ดาวน์โหลดวิดีโอ: {att_name}</a></div>'
                else:
                    attachments_html += f'<div class="att"><a href="{att_url}" target="_blank">📎 ไฟล์แนบ: {att_name}</a></div>'

                if att.size <= 8 * 1024 * 1024 and len(saved_files) < 9:
                    try:
                        saved_files.append(await att.to_file())
                    except Exception:
                        pass

            embeds_html = ""
            for emb in msg.embeds:
                emb_title = html.escape(emb.title) if emb.title else ""
                emb_desc = html.escape(emb.description).replace("\n", "<br>") if emb.description else ""
                if emb_title or emb_desc:
                    embeds_html += f'<div class="embed"><strong>{emb_title}</strong><div>{emb_desc}</div></div>'

            html_rows.append(f"""
            <div class="msg">
                <div class="meta"><span class="author">{author_name}</span> <span class="time">{time_str} UTC</span></div>
                <div class="content">{content_html}</div>
                {embeds_html}
                {attachments_html}
            </div>
            """)

        html_doc = f"""<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="UTF-8">
<title>Transcript - {html.escape(channel.name)}</title>
<style>
body {{ background-color: #313338; color: #dbdee1; font-family: sans-serif; padding: 20px; }}
.header {{ background: #2b2d31; padding: 15px; border-radius: 8px; margin-bottom: 20px; border-left: 4px solid #5865f2; }}
.msg {{ background: #2b2d31; padding: 12px 15px; border-radius: 8px; margin-bottom: 10px; }}
.meta {{ margin-bottom: 5px; }}
.author {{ font-weight: bold; color: #ffffff; }}
.time {{ font-size: 12px; color: #949ba4; margin-left: 8px; }}
.content {{ line-height: 1.5; word-wrap: break-word; }}
.embed {{ background: #1e1f22; border-left: 3px solid #5865f2; padding: 8px 12px; margin-top: 8px; border-radius: 4px; font-size: 14px; }}
.att {{ margin-top: 8px; }}
.att img {{ max-width: 450px; max-height: 450px; border-radius: 6px; border: 1px solid #1e1f22; }}
.att video {{ max-width: 450px; border-radius: 6px; }}
a {{ color: #00a8fc; text-decoration: none; }}
</style>
</head>
<body>
<div class="header">
    <h2>📁 ประวัติการสนทนา: #{html.escape(channel.name)}</h2>
    <p>สาเหตุการปิด: {html.escape(reason)} | จำนวนข้อความทั้งหมด: {msg_count}</p>
</div>
{''.join(html_rows) if html_rows else '<p>ไม่มีข้อความในห้องนี้</p>'}
</body>
</html>"""

        transcript_file = discord.File(io.BytesIO(html_doc.encode("utf-8")), filename=f"{channel.name}-transcript.html")
        all_files = [transcript_file] + saved_files

        embed = discord.Embed(
            title="📁 บันทึกการปิดและลบ Ticket",
            description=f"**ห้อง:** `{channel.name}`\n**สาเหตุ:** {reason}\n*(เปิดไฟล์ `.html` เพื่อดูหน้าต่างแชตพร้อมรูปภาพและวิดีโอทั้งหมด)*",
            color=discord.Color.orange(),
            timestamp=datetime.datetime.now(datetime.timezone.utc)
        )
        await log_channel.send(embed=embed, files=all_files)
    await channel.delete()

class TicketControlView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="🔒 ปิด Ticket (ลบห้อง)", style=discord.ButtonStyle.danger, custom_id="close_ticket_btn")
    async def close_ticket(self, interaction: discord.Interaction, button: ui.Button):
        if interaction.channel.name.startswith("pinned-"):
            await interaction.response.send_message("❌ **ห้องนี้ถูกตั้งค่า 'ห้ามลบ' ไว้!**\nหากต้องการลบห้องนี้ แอดมินต้องกดปุ่ม `📌 ปักหมุด (ห้ามลบ)` เพื่อปลดล็อกก่อนครับ", ephemeral=True)
            return
        await interaction.response.send_message("กำลังบันทึกประวัติแชต รูปภาพ และลบห้องนี้ใน 5 วินาที...")
        await asyncio.sleep(5)
        await close_and_delete_ticket(interaction.channel, f"ปิดโดย {interaction.user.mention}")

    @ui.button(label="📌 ปักหมุด (ห้ามลบ)", style=discord.ButtonStyle.secondary, custom_id="toggle_pin_ticket_btn")
    async def toggle_pin(self, interaction: discord.Interaction, button: ui.Button):
        is_staff = any(role.id in config["staff_role_ids"] for role in interaction.user.roles)
        if not is_staff and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ เฉพาะแอดมินเท่านั้นที่สามารถตั้งค่าห้ามลบห้องได้", ephemeral=True)
            return
        channel = interaction.channel
        if channel.name.startswith("ticket-"):
            await channel.edit(name=channel.name.replace("ticket-", "pinned-", 1))
            await interaction.response.send_message(f"📌 **{interaction.user.mention} ตั้งค่าห้องนี้เป็น 'ห้ามลบ' แล้ว**")
        elif channel.name.startswith("pinned-"):
            await channel.edit(name=channel.name.replace("pinned-", "ticket-", 1))
            await interaction.response.send_message(f"🔓 **{interaction.user.mention} ยกเลิกสถานะห้ามลบแล้ว**")

class CreateTicketView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="📩 เปิด Ticket", style=discord.ButtonStyle.primary, custom_id="create_ticket_btn")
    async def create_ticket(self, interaction: discord.Interaction, button: ui.Button):
        guild = interaction.guild
        category = guild.get_channel(config["ticket_category_id"])
        if not category:
            await interaction.response.send_message("❌ ตั้งค่า Category ไม่ถูกต้อง กรุณาใช้คำสั่ง `/set_ticket_category`", ephemeral=True)
            return

        user_tag = f"UID:{interaction.user.id}"
        uname = interaction.user.name.lower()
        for ch in category.text_channels:
            if ch.name.startswith("ticket-") or ch.name.startswith("pinned-"):
                if (ch.topic and user_tag in ch.topic) or ch.name in (f"ticket-{uname}", f"pinned-{uname}"):
                    await interaction.response.send_message(f"คุณมีห้องที่เปิดอยู่แล้ว: {ch.mention}", ephemeral=True)
                    return

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False, send_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True),
            guild.me: discord.PermissionOverwrite(read_messages=True, send_messages=True)
        }
        for role_id in config["staff_role_ids"]:
            role = guild.get_role(role_id)
            if role:
                overwrites[role] = discord.PermissionOverwrite(read_messages=True, send_messages=True)
        for blocked_id in config["blocked_role_ids"]:
            blocked_role = guild.get_role(blocked_id)
            if blocked_role:
                overwrites[blocked_role] = discord.PermissionOverwrite(read_messages=False, send_messages=False)

        ticket_num = config.get("ticket_counter", 0) + 1
        config["ticket_counter"] = ticket_num
        save_config(config)

        channel_name = f"ticket-{ticket_num:04d}"
        topic_text = f"ผู้เปิด: {interaction.user.name} | {user_tag}"

        ticket_channel = await guild.create_text_channel(
            name=channel_name,
            category=category,
            overwrites=overwrites,
            topic=topic_text
        )
        await interaction.response.send_message(f"สร้างห้องเรียบร้อยแล้ว: {ticket_channel.mention}", ephemeral=True)
        await ticket_channel.send(f"สวัสดี {interaction.user.mention} กรุณาแจ้งรายละเอียดที่ต้องการติดต่อ\n*(ระบบจะลบห้องอัตโนมัติหากไม่มีการพูดคุยเกิน {config['auto_close_hours']} ชั่วโมง ยกเว้นห้องที่แอดมินกดปักหมุดไว้)*", view=TicketControlView())

@tasks.loop(minutes=15)
async def check_inactive_tickets():
    category = bot.get_channel(config["ticket_category_id"])
    if not category:
        return
    now = datetime.datetime.now(datetime.timezone.utc)
    for channel in category.text_channels:
        if channel.name.startswith("ticket-"):
            try:
                last_msg = [msg async for msg in channel.history(limit=1)]
                last_time = last_msg[0].created_at if last_msg else channel.created_at
                if (now - last_time).total_seconds() >= config["auto_close_hours"] * 3600:
                    await channel.send("⏰ ไม่มีข้อความตอบกลับตามเวลาที่กำหนด ระบบกำลังบันทึกประวัติและลบห้องอัตโนมัติ...")
                    await asyncio.sleep(5)
                    await close_and_delete_ticket(channel, "ลบอัตโนมัติ (ไม่มีการตอบกลับตามเวลาที่กำหนด)")
            except Exception as e:
                print(f"Error checking channel {channel.name}: {e}")

class BanReportModal(ui.Modal, title="🚫 แบบฟอร์มแจ้งแบน / ตักเตือน"):
    player_id = ui.TextInput(label="แจ้งแบน ID (ชื่อในเกม)", placeholder="เช่น Ao_msin2004 หรือ BOXMZA_M", required=True)
    reason = ui.TextInput(label="หมายเหตุ (สาเหตุ)", placeholder="เช่น จงใจสแปมคิว, โปร", required=True)
    punishment = ui.TextInput(label="รูปแบบการแบน / บทลงโทษ", placeholder="เช่น ใบส้ม, ตักเตือน+แบน 1 ชม., แบนถาวร", required=True)
    evidence = ui.TextInput(label="ลิงก์หลักฐาน (หรือส่งไฟล์ในแชตก่อน)", placeholder="วางลิงก์ที่นี่ (ข้ามได้ถ้าส่งรูป/คลิปในแชตแล้ว)", required=False)

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        channel_id = config.get("ban_channel_id", 1576243031160397944)
        channel = interaction.guild.get_channel(channel_id)
        if not channel:
            await interaction.followup.send("❌ ไม่พบห้องแจ้งแบน กรุณาใช้คำสั่ง `/set_ban_channel` เพื่อตั้งค่าห้อง", ephemeral=True)
            return

        files_to_send = []
        now = datetime.datetime.now(datetime.timezone.utc)
        async for recent_msg in interaction.channel.history(limit=10):
            if recent_msg.author.id == interaction.user.id and recent_msg.attachments:
                if (now - recent_msg.created_at).total_seconds() <= 300:
                    for att in recent_msg.attachments:
                        files_to_send.append(await att.to_file())
                    try:
                        await recent_msg.delete()
                    except discord.Forbidden:
                        pass
                break

        msg = (
            f"**แจ้งแบนid :** {self.player_id.value}\n"
            f"**หมายเหตุ :** {self.reason.value}\n"
            f"**รูปแบบการแบน :** {self.punishment.value}\n"
        )
        if self.evidence.value:
            msg += f"{self.evidence.value}\n"
        msg += "@everyone"

        await channel.send(content=msg, files=files_to_send)
        await interaction.followup.send("✅ ส่งประกาศแจ้งแบนเรียบร้อยแล้ว!", ephemeral=True)

class BanButtonView(ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @ui.button(label="📝 กดปุ่มเพื่อแจ้งแบน / ตักเตือน", style=discord.ButtonStyle.danger, custom_id="open_ban_modal")
    async def ban_button(self, interaction: discord.Interaction, button: ui.Button):
        is_staff = any(role.id in config["staff_role_ids"] for role in interaction.user.roles)
        if not is_staff and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("❌ เฉพาะทีมงานหรือแอดมินเท่านั้นที่สามารถกดปุ่มนี้ได้", ephemeral=True)
            return
        await interaction.response.send_modal(BanReportModal())

@bot.tree.command(name="setup_register", description="เสกปุ่มลงทะเบียนรับยศ Roblox ในห้องนี้")
@app_commands.default_permissions(administrator=True)
async def slash_setup_register(interaction: discord.Interaction):
    embed = discord.Embed(title="📌 ลงทะเบียนเข้าใช้งานเซิร์ฟเวอร์", description="กรุณากดปุ่มสีเขียวด้านล่างเพื่อเปิดแบบฟอร์มสมัครสมาชิก\nระบบจะตรวจสอบชื่อ **Roblox** ของคุณก่อนอนุมัติยศอัตโนมัติครับ", color=discord.Color.green())
    await interaction.channel.send(embed=embed, view=RegisterButtonView())
    await interaction.response.send_message("✅ สร้างปุ่มลงทะเบียนเรียบร้อยแล้ว", ephemeral=True)

@bot.tree.command(name="setup_ticket", description="เสกปุ่มเปิด Ticket ในห้องนี้")
@app_commands.default_permissions(administrator=True)
async def slash_setup_ticket(interaction: discord.Interaction):
    embed = discord.Embed(title="🎫 ศูนย์ช่วยเหลือ / ติดต่อแอดมิน", description="กดปุ่มด้านล่างเพื่อเปิดห้องสนทนาส่วนตัวกับทีมงาน", color=discord.Color.blue())
    await interaction.channel.send(embed=embed, view=CreateTicketView())
    await interaction.response.send_message("✅ สร้างปุ่มเปิด Ticket เรียบร้อยแล้ว", ephemeral=True)

@bot.tree.command(name="setup_ban", description="เสกปุ่มแจ้งแบน / ตักเตือนผู้เล่นในห้องนี้")
@app_commands.default_permissions(administrator=True)
async def slash_setup_ban(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🚫 ระบบแจ้งแบน / ตักเตือนผู้เล่น",
        description="1. (ถ้ามีรูปหรือวิดีโอหลักฐาน) **ส่งไฟล์ลงในห้องนี้ก่อน**\n2. กดปุ่มสีแดงด้านล่างเพื่อกรอกข้อมูล ระบบจะดึงไฟล์และส่งเข้าห้องประกาศให้อัตโนมัติ",
        color=discord.Color.red()
    )
    await interaction.channel.send(embed=embed, view=BanButtonView())
    await interaction.response.send_message("✅ สร้างปุ่มแจ้งแบนเรียบร้อยแล้ว", ephemeral=True)

@bot.tree.command(name="set_ban_channel", description="ตั้งค่าห้องสำหรับส่งประกาศแจ้งแบน")
@app_commands.default_permissions(administrator=True)
async def set_ban_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    config["ban_channel_id"] = channel.id
    save_config(config)
    await interaction.response.send_message(f"✅ ตั้งค่าห้องแจ้งแบนเป็น {channel.mention} แล้ว", ephemeral=True)

@bot.tree.command(name="add_staff_role", description="เพิ่มยศทีมงานที่เห็นและตอบ Ticket ได้")
@app_commands.default_permissions(administrator=True)
async def add_staff_role(interaction: discord.Interaction, role: discord.Role):
    if role.id not in config["staff_role_ids"]:
        config["staff_role_ids"].append(role.id)
        save_config(config)
        await interaction.response.send_message(f"✅ เพิ่มยศ {role.mention} เข้าในทีมงาน Ticket แล้ว", ephemeral=True)
    else:
        await interaction.response.send_message(f"⚠️ ยศ {role.mention} อยู่ในรายชื่อทีมงานอยู่แล้ว", ephemeral=True)

@bot.tree.command(name="remove_staff_role", description="ลบยศทีมงานออกจาก Ticket")
@app_commands.default_permissions(administrator=True)
async def remove_staff_role(interaction: discord.Interaction, role: discord.Role):
    if role.id in config["staff_role_ids"]:
        config["staff_role_ids"].remove(role.id)
        save_config(config)
        await interaction.response.send_message(f"✅ ลบยศ {role.mention} ออกจากทีมงาน Ticket แล้ว", ephemeral=True)
    else:
        await interaction.response.send_message(f"⚠️ ไม่พบยศ {role.mention} ในรายชื่อทีมงาน", ephemeral=True)

@bot.tree.command(name="block_ticket_role", description="บล็อกยศห้ามเห็นและห้ามตอบ Ticket (เช่น ยศ CC)")
@app_commands.default_permissions(administrator=True)
async def block_ticket_role(interaction: discord.Interaction, role: discord.Role):
    if role.id not in config["blocked_role_ids"]:
        config["blocked_role_ids"].append(role.id)
        if role.id in config["staff_role_ids"]:
            config["staff_role_ids"].remove(role.id)
        save_config(config)
        await interaction.response.send_message(f"🚫 บล็อกยศ {role.mention} ไม่ให้เห็นและตอบ Ticket แล้ว", ephemeral=True)
    else:
        await interaction.response.send_message(f"⚠️ ยศ {role.mention} ถูกบล็อกอยู่แล้ว", ephemeral=True)

@bot.tree.command(name="unblock_ticket_role", description="ปลดบล็อกยศที่ถูกห้ามเห็น Ticket")
@app_commands.default_permissions(administrator=True)
async def unblock_ticket_role(interaction: discord.Interaction, role: discord.Role):
    if role.id in config["blocked_role_ids"]:
        config["blocked_role_ids"].remove(role.id)
        save_config(config)
        await interaction.response.send_message(f"✅ ปลดบล็อกยศ {role.mention} เรียบร้อยแล้ว", ephemeral=True)
    else:
        await interaction.response.send_message(f"⚠️ ยศ {role.mention} ไม่ได้ถูกบล็อกไว้", ephemeral=True)

@bot.tree.command(name="set_ticket_category", description="ตั้งค่าหมวดหมู่ (Category) สำหรับสร้างห้อง Ticket")
@app_commands.default_permissions(administrator=True)
async def set_ticket_category(interaction: discord.Interaction, category: discord.CategoryChannel):
    config["ticket_category_id"] = category.id
    save_config(config)
    await interaction.response.send_message(f"✅ ตั้งค่าหมวดหมู่ Ticket เป็น **{category.name}** แล้ว", ephemeral=True)

@bot.tree.command(name="set_log_channel", description="ตั้งค่าห้องสำหรับเก็บไฟล์ประวัติแชต (Log)")
@app_commands.default_permissions(administrator=True)
async def set_log_channel(interaction: discord.Interaction, channel: discord.TextChannel):
    config["log_channel_id"] = channel.id
    save_config(config)
    await interaction.response.send_message(f"✅ ตั้งค่าห้องเก็บประวัติแชตเป็น {channel.mention} แล้ว", ephemeral=True)

@bot.tree.command(name="set_register_role", description="ตั้งค่ายศที่จะแจกเมื่อลงทะเบียน Roblox สำเร็จ")
@app_commands.default_permissions(administrator=True)
async def set_register_role(interaction: discord.Interaction, role: discord.Role):
    config["register_role_id"] = role.id
    save_config(config)
    await interaction.response.send_message(f"✅ ตั้งค่ายศลงทะเบียนเป็น {role.mention} แล้ว", ephemeral=True)

@bot.tree.command(name="set_auto_close", description="ตั้งเวลาลบห้อง Ticket อัตโนมัติ (ชั่วโมง)")
@app_commands.default_permissions(administrator=True)
async def set_auto_close(interaction: discord.Interaction, hours: int):
    config["auto_close_hours"] = hours
    save_config(config)
    await interaction.response.send_message(f"✅ ตั้งเวลาลบห้องอัตโนมัติเป็น **{hours} ชั่วโมง** แล้ว", ephemeral=True)

@bot.tree.command(name="view_config", description="ดูการตั้งค่าปัจจุบันทั้งหมดของบอท")
@app_commands.default_permissions(administrator=True)
async def view_config(interaction: discord.Interaction):
    staff_mentions = [f"<@&{rid}>" for rid in config["staff_role_ids"]]
    blocked_mentions = [f"<@&{rid}>" for rid in config["blocked_role_ids"]]
    ban_ch_id = config.get("ban_channel_id", 1576243031160397944)
    embed = discord.Embed(title="⚙️ การตั้งค่าระบบบอทปัจจุบัน", color=discord.Color.blue())
    embed.add_field(name="ยศรับลงทะเบียน", value=f"<@&{config['register_role_id']}>", inline=True)
    embed.add_field(name="หมวดหมู่ Ticket", value=f"<#{config['ticket_category_id']}>", inline=True)
    embed.add_field(name="ห้อง Log แชต", value=f"<#{config['log_channel_id']}>", inline=True)
    embed.add_field(name="ห้องแจ้งแบน", value=f"<#{ban_ch_id}>", inline=True)
    embed.add_field(name="เวลาลบอัตโนมัติ", value=f"{config['auto_close_hours']} ชั่วโมง", inline=True)
    embed.add_field(name="เลข Ticket ล่าสุด", value=f"#{config.get('ticket_counter', 0):04d}", inline=True)
    embed.add_field(name="ยศทีมงาน (เห็น/ตอบได้)", value=", ".join(staff_mentions) or "ไม่มี", inline=False)
    embed.add_field(name="ยศที่ถูกบล็อก (ห้ามเห็น)", value=", ".join(blocked_mentions) or "ไม่มี", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.event
async def on_ready():
    bot.add_view(RegisterButtonView())
    bot.add_view(CreateTicketView())
    bot.add_view(TicketControlView())
    bot.add_view(BanButtonView())
    if not check_inactive_tickets.is_running():
        check_inactive_tickets.start()
    await bot.tree.sync()
    print(f"บอทออนไลน์พร้อมใช้งานคำสั่ง / แล้ว: {bot.user}")

bot.run(TOKEN)
