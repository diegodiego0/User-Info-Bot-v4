import json
import os
import asyncio
import re
from datetime import datetime
from telethon import TelegramClient, events, Button
from telethon.errors import FloodWaitError, UserNotParticipantError, ChatAdminRequiredError, ChannelPrivateError
from telethon.tl.functions.users import GetFullUserRequest
from telethon.tl.functions.channels import GetParticipantRequest
from telethon.tl.types import (
    ChannelParticipantAdmin, ChannelParticipantCreator,
    ChannelParticipantBanned
)

# ══════════════════════════════════════════════
# ⚙️  CONFIGURAÇÕES
# ══════════════════════════════════════════════
API_ID = 29214781
API_HASH = "9fc77b4f32302f4d4081a4839cc7ae1f"
PHONE = "+5588998225077"
BOT_TOKEN = "8618840827:AAEQx9qnUiDpjqzlMAoyjIxxGXbM_I71wQw"
OWNER_ID = 2061557102

FOLDER_PATH = "data"
FILE_PATH = os.path.join(FOLDER_PATH, "user_database.json")
GROUPS_DB_PATH = os.path.join(FOLDER_PATH, "groups_database.json")
LOG_PATH = os.path.join(FOLDER_PATH, "monitor.log")
SESSION_USER = "session_monitor"
SESSION_BOT = "session_bot"

ITEMS_PER_PAGE = 8
SCAN_INTERVAL = 3600
THREAD_SCAN_INTERVAL = 300
MAX_HISTORY = 50
BOT_VERSION = "4.0"
BOT_CODENAME = "773H Ultra"

# ══════════════════════════════════════════════
# 📁  BANCO DE DADOS JSON
# ══════════════════════════════════════════════
os.makedirs(FOLDER_PATH, exist_ok=True)

def carregar_dados() -> dict:
    if os.path.exists(FILE_PATH):
        try:
            with open(FILE_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return {}
    return {}

def salvar_dados(db: dict):
    try:
        with open(FILE_PATH, 'w', encoding='utf-8') as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
    except IOError as e:
        log(f"❌ Erro ao salvar banco: {e}")

def carregar_grupos_db() -> dict:
    if os.path.exists(GROUPS_DB_PATH):
        try:
            with open(GROUPS_DB_PATH, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            return {}
    return {}

def salvar_grupos_db(db: dict):
    try:
        with open(GROUPS_DB_PATH, 'w', encoding='utf-8') as f:
            json.dump(db, f, indent=2, ensure_ascii=False)
    except IOError as e:
        log(f"❌ Erro ao salvar banco de grupos: {e}")

def log(msg: str):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line)
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(line + "\n")
    except IOError:
        pass

# ══════════════════════════════════════════════
# 🤖  CLIENTES TELETHON
# ══════════════════════════════════════════════
user_client = TelegramClient(SESSION_USER, API_ID, API_HASH)
bot = TelegramClient(SESSION_BOT, API_ID, API_HASH)

scan_running = False
scan_stats = {"last_scan": None, "users_scanned": 0, "groups_scanned": 0, "changes_detected": 0}
thread_scan_active = True

def is_admin(user_id: int) -> bool:
    return user_id == OWNER_ID

def garantir_campos(db, uid):
    """Garante que campos novos existam no registro."""
    for campo, default in [("grupos_admin", []), ("grupos_banido", []), ("ultimo_visto", ""), ("grupos", [])]:
        if campo not in db[uid]:
            db[uid][campo] = default

async def registrar_interacao(event):
    try:
        user = await event.get_sender()
        if not user or getattr(user, 'bot', False):
            return
        uid = str(user.id)
        db = carregar_dados()
        nome = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Sem nome"
        username = f"@{user.username}" if user.username else "Nenhum"
        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        if uid not in db:
            db[uid] = {
                "id": user.id, "nome_atual": nome, "username_atual": username,
                "grupos": [], "grupos_admin": [], "grupos_banido": [],
                "primeiro_registro": agora, "historico": [],
                "origem": "interacao_bot", "ultimo_visto": agora
            }
            salvar_dados(db)
            log(f"➕ Novo usuário registrado via interação: {nome} ({uid})")
        else:
            changed = False
            db[uid]["ultimo_visto"] = agora
            garantir_campos(db, uid)
            if db[uid]["nome_atual"] != nome:
                db[uid]["historico"].append({"data": agora, "tipo": "NOME", "de": db[uid]["nome_atual"], "para": nome, "grupo": "Bot DM"})
                db[uid]["nome_atual"] = nome
                changed = True
            if db[uid]["username_atual"] != username:
                db[uid]["historico"].append({"data": agora, "tipo": "USER", "de": db[uid]["username_atual"], "para": username, "grupo": "Bot DM"})
                db[uid]["username_atual"] = username
                changed = True
            if changed and len(db[uid]["historico"]) > MAX_HISTORY:
                db[uid]["historico"] = db[uid]["historico"][-MAX_HISTORY:]
            salvar_dados(db)
    except Exception as e:
        log(f"⚠️ Erro ao registrar interação: {e}")

# ══════════════════════════════════════════════
# 🔔  NOTIFICAÇÃO
# ══════════════════════════════════════════════
async def notificar(texto: str):
    try:
        await bot.send_message(OWNER_ID, texto, parse_mode='md')
    except Exception as e:
        log(f"Erro notificação: {e}")

# ══════════════════════════════════════════════
# 🌐  CONSULTA VIA API TELEGRAM
# ══════════════════════════════════════════════
async def consultar_telegram_api(query: str) -> dict:
    try:
        if query.isdigit():
            entity = await user_client.get_entity(int(query))
        else:
            entity = await user_client.get_entity(query)

        if not entity:
            return None

        full_user = None
        try:
            full_user = await user_client(GetFullUserRequest(entity.id))
        except Exception:
            pass

        nome = f"{entity.first_name or ''} {entity.last_name or ''}".strip() or "Sem nome"
        username = f"@{entity.username}" if entity.username else "Nenhum"
        agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")

        dados_api = {
            "id": entity.id, "nome": nome, "username": username,
            "telefone": entity.phone if hasattr(entity, 'phone') and entity.phone else "Oculto",
            "bot": getattr(entity, 'bot', False),
            "verificado": getattr(entity, 'verified', False),
            "restrito": getattr(entity, 'restricted', False),
            "premium": getattr(entity, 'premium', False),
            "foto_perfil": bool(entity.photo) if hasattr(entity, 'photo') else False,
            "bio": "", "consultado_em": agora
        }

        if full_user and hasattr(full_user, 'full_user'):
            dados_api["bio"] = full_user.full_user.about or ""

        db = carregar_dados()
        uid = str(entity.id)
        if uid not in db:
            db[uid] = {
                "id": entity.id, "nome_atual": nome, "username_atual": username,
                "grupos": [], "grupos_admin": [], "grupos_banido": [],
                "primeiro_registro": agora, "historico": [],
                "origem": "consulta_api", "ultimo_visto": agora, "dados_api": dados_api
            }
            log(f"➕ Novo usuário via API Telegram: {nome} ({uid})")
        else:
            db[uid]["dados_api"] = dados_api
            db[uid]["ultimo_visto"] = agora
            garantir_campos(db, uid)
        salvar_dados(db)
        return dados_api
    except Exception as e:
        log(f"⚠️ Erro consulta API Telegram: {e}")
        return None

async def verificar_status_em_grupos(user_id: int) -> dict:
    resultado = {"admin_em": [], "banido_de": [], "membro_de": []}
    try:
        async for dialog in user_client.iter_dialogs():
            if not (dialog.is_group or dialog.is_channel):
                continue
            try:
                participant = await user_client(GetParticipantRequest(channel=dialog.id, participant=user_id))
                p = participant.participant
                if isinstance(p, (ChannelParticipantAdmin, ChannelParticipantCreator)):
                    cargo = "Criador" if isinstance(p, ChannelParticipantCreator) else "Admin"
                    resultado["admin_em"].append({"grupo": dialog.name, "cargo": cargo})
                elif isinstance(p, ChannelParticipantBanned):
                    resultado["banido_de"].append({"grupo": dialog.name})
                else:
                    resultado["membro_de"].append(dialog.name)
            except (UserNotParticipantError, ChatAdminRequiredError, ChannelPrivateError):
                continue
            except FloodWaitError as e:
                await asyncio.sleep(e.seconds)
            except Exception:
                continue
    except Exception as e:
        log(f"⚠️ Erro ao verificar status em grupos: {e}")
    return resultado

# ══════════════════════════════════════════════
# 🎨  INTERFACE — MENUS INLINE
# ══════════════════════════════════════════════
def menu_principal_buttons(user_id: int = 0):
    btns = [
        [Button.inline("🔍 Buscar Usuário", b"cmd_buscar"),
         Button.inline("📊 Estatísticas", b"cmd_stats")],
        [Button.inline("🌐 Consultar Telegram", b"cmd_tg_search"),
         Button.inline("📋 Últimas Alterações", b"cmd_recent")],
    ]
    if is_admin(user_id):
        btns.append([Button.inline("🔄 Iniciar Varredura", b"cmd_scan"),
                      Button.inline("📂 Grupos Monitorados", b"cmd_groups")])
        btns.append([Button.inline("📤 Exportar Banco", b"cmd_export"),
                      Button.inline("⚙️ Configurações", b"cmd_config")])
        btns.append([Button.inline("🧵 Threads", b"cmd_threads")])
    btns.append([Button.inline("ℹ️ Sobre", b"cmd_about")])
    return btns

def voltar_button():
    return [[Button.inline("🔙 Menu Principal", b"cmd_menu")]]

def paginar_buttons(prefix: str, page: int, total_pages: int):
    btns = []
    nav = []
    if page > 0:
        nav.append(Button.inline("◀️ Anterior", f"{prefix}_page_{page - 1}".encode()))
    nav.append(Button.inline(f"📄 {page + 1}/{total_pages}", b"noop"))
    if page < total_pages - 1:
        nav.append(Button.inline("Próxima ▶️", f"{prefix}_page_{page + 1}".encode()))
    btns.append(nav)
    btns.append([Button.inline("🔙 Menu Principal", b"cmd_menu")])
    return btns

# ══════════════════════════════════════════════
# 🔍  BUSCA AVANÇADA
# ══════════════════════════════════════════════
def buscar_usuario(query: str) -> list:
    db = carregar_dados()
    query_lower = query.lower().lstrip('@')
    results = []
    for uid, dados in db.items():
        if query == uid:
            results.append(dados)
            continue
        username = dados.get("username_atual", "").lower().lstrip('@')
        if username and query_lower == username:
            results.insert(0, dados)
            continue
        nome = dados.get("nome_atual", "").lower()
        if query_lower in nome or query_lower in username:
            results.append(dados)
    return results

def formatar_perfil(dados: dict) -> str:
    uid = dados.get("id", "?")
    nome = dados.get("nome_atual", "Desconhecido")
    username = dados.get("username_atual", "Nenhum")
    historico = dados.get("historico", [])
    total_changes = len(historico)
    grupos = dados.get("grupos", [])
    grupos_admin = dados.get("grupos_admin", [])
    grupos_banido = dados.get("grupos_banido", [])
    origem = dados.get("origem", "desconhecida")
    ultimo_visto = dados.get("ultimo_visto", "N/A")
    dados_api = dados.get("dados_api", {})

    recent = historico[-5:]
    hist_text = ""
    for h in reversed(recent):
        emoji = "📛" if h.get("tipo") == "NOME" else "🆔"
        hist_text += f"  {emoji} `{h['data']}` — {h['de']} ➜ {h['para']}\n"
    if not hist_text:
        hist_text = "  _Nenhuma alteração registrada_\n"

    first_seen = dados.get("primeiro_registro", "N/A")
    last_change = historico[-1]["data"] if historico else "N/A"

    badges = ""
    if dados_api.get("premium"): badges += "⭐ "
    if dados_api.get("verificado"): badges += "✅ "
    if dados_api.get("bot"): badges += "🤖 "

    admin_text = ""
    if grupos_admin:
        for g in grupos_admin[:5]:
            cargo = g.get("cargo", "Admin")
            e = "👑" if cargo == "Criador" else "🛡️"
            admin_text += f"  {e} {g.get('grupo', '?')} ({cargo})\n"
        if len(grupos_admin) > 5:
            admin_text += f"  _...e mais {len(grupos_admin) - 5}_\n"
    else:
        admin_text = "  _Nenhum grupo como admin_\n"

    ban_text = ""
    if grupos_banido:
        for g in grupos_banido[:5]:
            ban_text += f"  🚫 {g.get('grupo', '?')}\n"
        if len(grupos_banido) > 5:
            ban_text += f"  _...e mais {len(grupos_banido) - 5}_\n"
    else:
        ban_text = "  _Nenhum ban registrado_\n"

    bio_text = dados_api.get("bio", "") if dados_api else ""
    bio_line = f"\n📝 **Bio:** _{bio_text}_" if bio_text else ""

    return f"""╔══════════════════════════════╗
║  🕵️ **PERFIL DO USUÁRIO** {badges}   ║
╚══════════════════════════════╝

👤 **Nome:** `{nome}`
🆔 **Username:** `{username}`
🔢 **ID:** `{uid}`{bio_line}
🏷️ **Origem:** `{origem}`
🕐 **Último visto:** `{ultimo_visto}`

📊 **Resumo:**
├ 📝 Total de alterações: **{total_changes}**
├ 📅 Primeiro registro: `{first_seen}`
├ 🕐 Última alteração: `{last_change}`
├ 📂 Grupos: **{len(grupos)}**
├ 👑 Admin em: **{len(grupos_admin)}**
└ 🚫 Banido de: **{len(grupos_banido)}**

👑 **Admin em:**
{admin_text}
🚫 **Banido de:**
{ban_text}
📜 **Últimas Alterações:**
{hist_text}
━━━━━━━━━━━━━━━━━━━━━
_👨‍💻 @Edkd1 | v{BOT_VERSION}_"""

def formatar_perfil_api(dados_api: dict) -> str:
    badges = ""
    if dados_api.get("premium"): badges += "⭐ Premium "
    if dados_api.get("verificado"): badges += "✅ Verificado "
    if dados_api.get("bot"): badges += "🤖 Bot "

    bio = dados_api.get("bio", "")
    bio_line = f"\n📝 **Bio:** _{bio}_" if bio else ""

    return f"""╔══════════════════════════════╗
║  🌐 **CONSULTA TELEGRAM API**  ║
╚══════════════════════════════╝

👤 **Nome:** `{dados_api.get('nome', '?')}`
🆔 **Username:** `{dados_api.get('username', 'Nenhum')}`
🔢 **ID:** `{dados_api.get('id', '?')}`
📞 **Telefone:** `{dados_api.get('telefone', 'Oculto')}`{bio_line}

🏷️ **Badges:** {badges if badges else '_Nenhum_'}
📸 **Foto:** {'✅' if dados_api.get('foto_perfil') else '❌'}
🔒 **Restrito:** {'⚠️ Sim' if dados_api.get('restrito') else '✅ Não'}

🕐 **Consultado:** `{dados_api.get('consultado_em', 'N/A')}`

━━━━━━━━━━━━━━━━━━━━━
_👨‍💻 @Edkd1 | v{BOT_VERSION}_"""

# ══════════════════════════════════════════════
# 📡  VARREDURA DE GRUPOS
# ══════════════════════════════════════════════
async def executar_varredura(notify_chat=None):
    global scan_running, scan_stats
    if scan_running:
        if notify_chat:
            await bot.send_message(notify_chat, "⚠️ Uma varredura já está em andamento!")
        return

    scan_running = True
    scan_stats = {"last_scan": None, "users_scanned": 0, "groups_scanned": 0, "changes_detected": 0}
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    scan_stats["last_scan"] = agora
    db = carregar_dados()
    groups_db = carregar_grupos_db()

    if notify_chat:
        await bot.send_message(notify_chat, "🔄 **Varredura iniciada...**\n\n⏳ Analisando grupos.\nVocê será notificado ao finalizar.", parse_mode='md')

    log("🔄 Varredura iniciada")

    try:
        async for dialog in user_client.iter_dialogs():
            if not (dialog.is_group or dialog.is_channel):
                continue

            nome_grupo = dialog.name
            gid = str(dialog.id)
            scan_stats["groups_scanned"] += 1
            log(f"📂 Varrendo: {nome_grupo}")

            if gid not in groups_db:
                groups_db[gid] = {"id": dialog.id, "nome": nome_grupo, "tipo": "grupo" if dialog.is_group else "canal",
                    "primeiro_scan": agora, "ultimo_scan": agora, "membros_coletados": 0, "scan_possivel": True}
            else:
                groups_db[gid]["nome"] = nome_grupo
                groups_db[gid]["ultimo_scan"] = agora

            try:
                membros_count = 0
                async for user in user_client.iter_participants(dialog.id):
                    if user.bot:
                        continue

                    uid = str(user.id)
                    nome_atual = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Sem nome"
                    user_atual = f"@{user.username}" if user.username else "Nenhum"
                    scan_stats["users_scanned"] += 1
                    membros_count += 1

                    if uid not in db:
                        db[uid] = {"id": user.id, "nome_atual": nome_atual, "username_atual": user_atual,
                            "grupos": [nome_grupo], "grupos_admin": [], "grupos_banido": [],
                            "primeiro_registro": agora, "historico": [], "origem": "varredura", "ultimo_visto": agora}
                    else:
                        db[uid]["ultimo_visto"] = agora
                        garantir_campos(db, uid)
                        if nome_grupo not in db[uid]["grupos"]:
                            db[uid]["grupos"].append(nome_grupo)

                        if db[uid]["nome_atual"] != nome_atual:
                            scan_stats["changes_detected"] += 1
                            db[uid]["historico"].append({"data": agora, "tipo": "NOME", "de": db[uid]["nome_atual"], "para": nome_atual, "grupo": nome_grupo})
                            await notificar(f"🔔 **ALTERAÇÃO DE NOME**\n\n👤 ID: `{uid}`\n❌ Antigo: `{db[uid]['nome_atual']}`\n✅ Novo: `{nome_atual}`\n📍 Grupo: _{nome_grupo}_")
                            db[uid]["nome_atual"] = nome_atual

                        if db[uid]["username_atual"] != user_atual:
                            scan_stats["changes_detected"] += 1
                            db[uid]["historico"].append({"data": agora, "tipo": "USER", "de": db[uid]["username_atual"], "para": user_atual, "grupo": nome_grupo})
                            await notificar(f"🆔 **MUDANÇA DE USERNAME**\n\n👤 Nome: `{nome_atual}`\n❌ Antigo: `{db[uid]['username_atual']}`\n✅ Novo: `{user_atual}`\n📍 Grupo: _{nome_grupo}_")
                            db[uid]["username_atual"] = user_atual

                        if len(db[uid]["historico"]) > MAX_HISTORY:
                            db[uid]["historico"] = db[uid]["historico"][-MAX_HISTORY:]

                    # Verifica admin/ban
                    try:
                        participant = await user_client(GetParticipantRequest(channel=dialog.id, participant=user.id))
                        p = participant.participant
                        if isinstance(p, (ChannelParticipantAdmin, ChannelParticipantCreator)):
                            cargo = "Criador" if isinstance(p, ChannelParticipantCreator) else "Admin"
                            db[uid]["grupos_admin"] = [g for g in db[uid].get("grupos_admin", []) if g.get("grupo") != nome_grupo]
                            db[uid]["grupos_admin"].append({"grupo": nome_grupo, "cargo": cargo})
                        elif isinstance(p, ChannelParticipantBanned):
                            existing = [g.get("grupo") for g in db[uid].get("grupos_banido", [])]
                            if nome_grupo not in existing:
                                db[uid]["grupos_banido"].append({"grupo": nome_grupo, "data": agora})
                    except Exception:
                        pass

                groups_db[gid]["membros_coletados"] = membros_count
                groups_db[gid]["scan_possivel"] = True

            except FloodWaitError as e:
                log(f"⏳ FloodWait: aguardando {e.seconds}s")
                await asyncio.sleep(e.seconds)
            except (ChatAdminRequiredError, ChannelPrivateError):
                groups_db[gid]["scan_possivel"] = False
                continue
            except Exception as e:
                log(f"⚠️ Erro no grupo {nome_grupo}: {e}")
                continue

    except Exception as e:
        log(f"❌ Erro na varredura: {e}")
    finally:
        salvar_dados(db)
        salvar_grupos_db(groups_db)
        scan_running = False
        log(f"✅ Varredura concluída: {scan_stats['groups_scanned']} grupos, {scan_stats['users_scanned']} usuários, {scan_stats['changes_detected']} alterações")

    if notify_chat:
        await bot.send_message(notify_chat,
            f"✅ **Varredura Concluída!**\n\n📂 Grupos: **{scan_stats['groups_scanned']}**\n👥 Usuários: **{scan_stats['users_scanned']}**\n🔔 Alterações: **{scan_stats['changes_detected']}**\n🕐 `{agora}`",
            parse_mode='md', buttons=voltar_button())

# ══════════════════════════════════════════════
# 🧵  THREADS DE ATUALIZAÇÃO CONTÍNUA
# ══════════════════════════════════════════════
async def thread_atualizar_grupo(dialog):
    gid = str(dialog.id)
    nome_grupo = dialog.name
    db = carregar_dados()
    groups_db = carregar_grupos_db()
    agora = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    changes = 0

    if gid not in groups_db:
        groups_db[gid] = {"id": dialog.id, "nome": nome_grupo, "tipo": "grupo" if dialog.is_group else "canal",
            "primeiro_scan": agora, "ultimo_scan": agora, "membros_coletados": 0, "scan_possivel": True}
    else:
        groups_db[gid]["ultimo_scan"] = agora
        groups_db[gid]["nome"] = nome_grupo

    try:
        membros_count = 0
        async for user in user_client.iter_participants(dialog.id):
            if user.bot:
                continue
            uid = str(user.id)
            nome_atual = f"{user.first_name or ''} {user.last_name or ''}".strip() or "Sem nome"
            user_atual = f"@{user.username}" if user.username else "Nenhum"
            membros_count += 1

            if uid not in db:
                db[uid] = {"id": user.id, "nome_atual": nome_atual, "username_atual": user_atual,
                    "grupos": [nome_grupo], "grupos_admin": [], "grupos_banido": [],
                    "primeiro_registro": agora, "historico": [], "origem": "thread_scan", "ultimo_visto": agora}
                changes += 1
            else:
                db[uid]["ultimo_visto"] = agora
                garantir_campos(db, uid)
                if nome_grupo not in db[uid]["grupos"]:
                    db[uid]["grupos"].append(nome_grupo)
                if db[uid]["nome_atual"] != nome_atual:
                    changes += 1
                    db[uid]["historico"].append({"data": agora, "tipo": "NOME", "de": db[uid]["nome_atual"], "para": nome_atual, "grupo": nome_grupo})
                    db[uid]["nome_atual"] = nome_atual
                if db[uid]["username_atual"] != user_atual:
                    changes += 1
                    db[uid]["historico"].append({"data": agora, "tipo": "USER", "de": db[uid]["username_atual"], "para": user_atual, "grupo": nome_grupo})
                    db[uid]["username_atual"] = user_atual
                if len(db[uid]["historico"]) > MAX_HISTORY:
                    db[uid]["historico"] = db[uid]["historico"][-MAX_HISTORY:]

        groups_db[gid]["membros_coletados"] = membros_count
        groups_db[gid]["scan_possivel"] = True
    except (ChatAdminRequiredError, ChannelPrivateError):
        groups_db[gid]["scan_possivel"] = False
    except FloodWaitError as e:
        await asyncio.sleep(e.seconds)
    except Exception as e:
        log(f"⚠️ Thread erro em {nome_grupo}: {e}")

    salvar_dados(db)
    salvar_grupos_db(groups_db)
    return changes

async def executar_threads_atualizacao():
    global thread_scan_active
    while True:
        if not thread_scan_active:
            await asyncio.sleep(30)
            continue
        log("🧵 Threads de atualização iniciadas")
        total_changes = 0
        total_groups = 0
        try:
            async for dialog in user_client.iter_dialogs():
                if not thread_scan_active:
                    break
                if not (dialog.is_group or dialog.is_channel):
                    continue
                total_groups += 1
                try:
                    changes = await thread_atualizar_grupo(dialog)
                    total_changes += changes
                except Exception as e:
                    log(f"⚠️ Thread falhou para {dialog.name}: {e}")
                await asyncio.sleep(2)
        except Exception as e:
            log(f"❌ Erro nas threads: {e}")
        log(f"🧵 Threads concluídas: {total_groups} grupos, {total_changes} alterações")
        await asyncio.sleep(THREAD_SCAN_INTERVAL)

# ══════════════════════════════════════════════
# 🎮  HANDLERS DO BOT
# ══════════════════════════════════════════════
@bot.on(events.NewMessage(pattern='/start'))
async def cmd_start(event):
    await registrar_interacao(event)
    sender = await event.get_sender()
    uid = sender.id if sender else 0

    db = carregar_dados()
    user_info = ""
    uid_str = str(uid)
    if uid_str in db:
        d = db[uid_str]
        user_info = f"""
━━━━━━━━━━━━━━━━━━━━━
📌 **Seu Perfil no Sistema:**
├ 👤 `{d.get('nome_atual', 'N/A')}`
├ 📂 Grupos: **{len(d.get('grupos', []))}** | 👑 Admin: **{len(d.get('grupos_admin', []))}** | 🚫 Bans: **{len(d.get('grupos_banido', []))}**
├ 📝 Alterações: **{len(d.get('historico', []))}**
└ 🕐 Desde: `{d.get('primeiro_registro', 'N/A')}`"""

    await event.respond(
        f"""╔══════════════════════════════════╗
║  🕵️ **User Info Bot Pro v{BOT_VERSION}**     ║
║  _{BOT_CODENAME}_                     ║
╚══════════════════════════════════╝

🔍 **Busque** por ID, @username ou nome
🌐 **Consulte** via API Telegram
📊 **Monitore** alterações em tempo real
👑 **Descubra** grupos como admin
🚫 **Verifique** bans registrados
🧵 **Threads** atualizando em tempo real
{user_info}

━━━━━━━━━━━━━━━━━━━━━
👨‍💻 _Créditos: Edivaldo Silva @Edkd1_
⚡ _Powered by {BOT_CODENAME}_
━━━━━━━━━━━━━━━━━━━━━""",
        parse_mode='md', buttons=menu_principal_buttons(uid))

@bot.on(events.NewMessage(pattern='/menu'))
async def cmd_menu_msg(event):
    await registrar_interacao(event)
    await cmd_start(event)

@bot.on(events.NewMessage(pattern='/id'))
async def cmd_get_id(event):
    await registrar_interacao(event)
    chat = await event.get_chat()
    sender = await event.get_sender()
    await event.reply(f"🔢 **IDs**\n├ 💬 Chat: `{event.chat_id}`\n├ 👤 Seu: `{sender.id if sender else 'N/A'}`\n└ 📛 `{chat.title if hasattr(chat, 'title') else 'DM'}`", parse_mode='md')

@bot.on(events.NewMessage(pattern=r'/buscar\s+(.+)'))
async def cmd_buscar_text(event):
    await registrar_interacao(event)
    query = event.pattern_match.group(1).strip()
    results = buscar_usuario(query)

    if not results:
        await event.reply("🔎 _Não encontrado no banco. Consultando API..._", parse_mode='md')
        dados_api = await consultar_telegram_api(query)
        if dados_api:
            uid = str(dados_api["id"])
            db = carregar_dados()
            if uid in db:
                status = await verificar_status_em_grupos(dados_api["id"])
                db[uid]["grupos_admin"] = [{"grupo": g["grupo"], "cargo": g["cargo"]} for g in status["admin_em"]]
                db[uid]["grupos_banido"] = [{"grupo": g["grupo"]} for g in status["banido_de"]]
                salvar_dados(db)
                await event.reply(formatar_perfil(db[uid]), parse_mode='md', buttons=[
                    [Button.inline("🌐 Dados API", f"apiview_{uid}".encode())],
                    [Button.inline("📜 Histórico", f"hist_{uid}_0".encode())],
                    [Button.inline("👑 Admin", f"gadmin_{uid}_0".encode()), Button.inline("🚫 Bans", f"gban_{uid}_0".encode())],
                    [Button.inline("🔙 Menu", b"cmd_menu")]])
            else:
                await event.reply(formatar_perfil_api(dados_api), parse_mode='md', buttons=voltar_button())
            return
        await event.reply("❌ **Nenhum usuário encontrado.**\n💡 Tente ID, @username ou nome.", parse_mode='md', buttons=voltar_button())
        return

    if len(results) == 1:
        uid = str(results[0]["id"])
        await event.reply(formatar_perfil(results[0]), parse_mode='md', buttons=[
            [Button.inline("🌐 API", f"apilookup_{uid}".encode())],
            [Button.inline("📜 Histórico", f"hist_{uid}_0".encode())],
            [Button.inline("👑 Admin", f"gadmin_{uid}_0".encode()), Button.inline("🚫 Bans", f"gban_{uid}_0".encode())],
            [Button.inline("📂 Grupos", f"gmember_{uid}_0".encode())],
            [Button.inline("🔙 Menu", b"cmd_menu")]])
    else:
        text = f"🔍 **{len(results)} resultados para** `{query}`:\n\n"
        btns = []
        for r in results[:10]:
            label = f"👤 {r['nome_atual']} | {r['username_atual']}"
            btns.append([Button.inline(label[:40], f"profile_{r['id']}".encode())])
        btns.append([Button.inline("🔙 Menu", b"cmd_menu")])
        await event.reply(text, parse_mode='md', buttons=btns)

# ══════════════════════════════════════════════
# 🔘  HANDLERS DE CALLBACK
# ══════════════════════════════════════════════
search_pending = {}
tg_search_pending = {}

@bot.on(events.CallbackQuery)
async def callback_handler(event):
    global thread_scan_active
    data = event.data.decode()
    chat_id = event.chat_id
    sender_id = event.sender_id

    try:
        message = await event.get_message()

        if data == "cmd_menu":
            await message.edit(f"╔══════════════════════════════════╗\n║  🕵️ **User Info Bot Pro v{BOT_VERSION}**     ║\n╚══════════════════════════════════╝\n\nSelecione uma opção:", parse_mode='md', buttons=menu_principal_buttons(sender_id))

        elif data == "cmd_buscar":
            search_pending[chat_id] = True
            await message.edit("🔍 **Modo de Busca Ativo**\n\n• 🔢 **ID** — ex: `123456789`\n• 🆔 **@username** — ex: `@exemplo`\n• 📛 **Nome** — ex: `João`\n\n💡 _Busca automaticamente via API se não encontrar!_\n\n_Aguardando..._", parse_mode='md', buttons=voltar_button())

        elif data == "cmd_tg_search":
            tg_search_pending[chat_id] = True
            await message.edit("🌐 **Consulta Direta — API Telegram**\n\n• 🔢 **ID numérico**\n• 🆔 **@username**\n\n⚡ _Salva automaticamente no banco_\n\n_Aguardando..._", parse_mode='md', buttons=voltar_button())

        elif data == "cmd_stats":
            db = carregar_dados()
            groups_db = carregar_grupos_db()
            total_users = len(db)
            total_changes = sum(len(d.get("historico", [])) for d in db.values())
            total_names = sum(1 for d in db.values() for h in d.get("historico", []) if h["tipo"] == "NOME")
            total_usernames = sum(1 for d in db.values() for h in d.get("historico", []) if h["tipo"] == "USER")
            with_history = sum(1 for d in db.values() if d.get("historico"))
            total_admins = sum(1 for d in db.values() if d.get("grupos_admin"))
            total_bans = sum(len(d.get("grupos_banido", [])) for d in db.values())
            total_groups_db = len(groups_db)
            scan_possiveis = sum(1 for g in groups_db.values() if g.get("scan_possivel", False))
            last = scan_stats.get("last_scan", "Nunca")

            origens = {}
            for d in db.values():
                o = d.get("origem", "?")
                origens[o] = origens.get(o, 0) + 1
            origem_text = "".join(f"├ 🏷️ {o}: **{c}**\n" for o, c in sorted(origens.items(), key=lambda x: -x[1]))

            await message.edit(
                f"""╔══════════════════════════╗
║  📊 **ESTATÍSTICAS**       ║
╚══════════════════════════╝

👥 **Banco:** **{total_users}** usuários | **{total_groups_db}** grupos ({scan_possiveis} com scan)
├ 🔔 Com alterações: **{with_history}** | 👑 Admins: **{total_admins}** | 🚫 Bans: **{total_bans}**
└ 📊 Cobertura: **{(with_history/total_users*100) if total_users else 0:.1f}%**

📝 **Alterações:** 📛 Nomes: **{total_names}** | 🆔 Users: **{total_usernames}** | Total: **{total_changes}**

🏷️ **Origens:**
{origem_text}
⚙️ Última varredura: `{last}` | Threads: **{'✅' if thread_scan_active else '❌'}**
💾 Banco: **{os.path.getsize(FILE_PATH) // 1024 if os.path.exists(FILE_PATH) else 0} KB**""",
                parse_mode='md', buttons=voltar_button())

        elif data == "cmd_scan":
            if not is_admin(sender_id):
                await event.answer("🔒 Apenas o administrador.", alert=True)
                return
            if scan_running:
                await event.answer("⏳ Já em andamento!", alert=True)
            else:
                await event.answer("🔄 Varredura iniciada!")
                asyncio.create_task(executar_varredura(notify_chat=chat_id))

        elif data == "cmd_groups" or data.startswith("groups_page_"):
            if not is_admin(sender_id):
                await event.answer("🔒 Apenas o administrador.", alert=True)
                return
            page = int(data.split("_")[-1]) if data.startswith("groups_page_") else 0
            groups_db = carregar_grupos_db()
            all_groups = sorted(groups_db.values(), key=lambda x: x.get("nome", ""))
            total = len(all_groups)
            total_pages = max(1, (total + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
            page = min(page, total_pages - 1)
            chunk = all_groups[page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE]

            if not chunk:
                text = "📂 **Nenhum grupo registrado.**\nInicie uma varredura."
            else:
                text = f"📂 **Grupos** (pág. {page + 1}/{total_pages})\n\n"
                for g in chunk:
                    icon = "✅" if g.get("scan_possivel") else "🔒"
                    text += f"{icon} **{g.get('nome', '?')}**\n   👥 {g.get('membros_coletados', 0)} | `{g.get('ultimo_scan', 'Nunca')}`\n\n"
            await message.edit(text, parse_mode='md', buttons=paginar_buttons("groups", page, total_pages))

        elif data == "cmd_threads":
            if not is_admin(sender_id):
                await event.answer("🔒", alert=True)
                return
            await message.edit(f"🧵 **Threads:** {'✅ ATIVAS' if thread_scan_active else '❌ PAUSADAS'}\n⏱️ Intervalo: **{THREAD_SCAN_INTERVAL // 60} min**\n\n_Varrem todos os grupos em segundo plano._", parse_mode='md', buttons=[
                [Button.inline("⏸️ Pausar" if thread_scan_active else "▶️ Ativar", b"toggle_threads")],
                [Button.inline("🔙 Menu", b"cmd_menu")]])

        elif data == "toggle_threads":
            if not is_admin(sender_id):
                await event.answer("🔒", alert=True)
                return
            thread_scan_active = not thread_scan_active
            await event.answer(f"Threads {'ativadas ✅' if thread_scan_active else 'pausadas ⏸️'}!", alert=True)
            await message.edit(f"🧵 **Threads:** {'✅ ATIVAS' if thread_scan_active else '❌ PAUSADAS'}", parse_mode='md', buttons=[
                [Button.inline("⏸️ Pausar" if thread_scan_active else "▶️ Ativar", b"toggle_threads")],
                [Button.inline("🔙 Menu", b"cmd_menu")]])

        elif data == "cmd_recent" or data.startswith("recent_page_"):
            page = int(data.split("_")[-1]) if data.startswith("recent_page_") else 0
            db = carregar_dados()
            all_changes = []
            for uid, dados in db.items():
                for h in dados.get("historico", []):
                    all_changes.append({**h, "uid": uid, "nome": dados["nome_atual"]})
            all_changes.sort(key=lambda x: x["data"], reverse=True)
            total = len(all_changes)
            total_pages = max(1, (total + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
            page = min(page, total_pages - 1)
            chunk = all_changes[page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE]

            if not chunk:
                text = "📋 **Nenhuma alteração registrada.**"
            else:
                text = f"📋 **Últimas Alterações** (pág. {page + 1}/{total_pages})\n\n"
                for c in chunk:
                    emoji = "📛" if c["tipo"] == "NOME" else "🆔"
                    text += f"{emoji} `{c['data']}`\n   👤 {c['nome']} — {c['de']} ➜ {c['para']}\n\n"
            await message.edit(text, parse_mode='md', buttons=paginar_buttons("recent", page, total_pages))

        elif data == "cmd_export":
            if not is_admin(sender_id):
                await event.answer("🔒", alert=True)
                return
            if os.path.exists(FILE_PATH):
                await bot.send_file(chat_id, FILE_PATH, caption=f"📤 **Banco exportado!** 👥 {len(carregar_dados())} usuários", parse_mode='md')
                if os.path.exists(GROUPS_DB_PATH):
                    await bot.send_file(chat_id, GROUPS_DB_PATH, caption="📂 **Grupos exportado!**", parse_mode='md')
                await event.answer("✅ Enviado!")
            else:
                await event.answer("❌ Banco vazio!", alert=True)

        elif data == "cmd_config":
            await message.edit(
                f"⚙️ **Configurações**\n\n🔄 Varredura: **{SCAN_INTERVAL // 60} min** | 🧵 Threads: **{THREAD_SCAN_INTERVAL // 60} min** ({'✅' if thread_scan_active else '❌'})\n📜 Máx hist: **{MAX_HISTORY}** | 📄 Pág: **{ITEMS_PER_PAGE}**\n💾 `{FILE_PATH}` | `{GROUPS_DB_PATH}`",
                parse_mode='md', buttons=voltar_button())

        elif data == "cmd_about":
            await message.edit(
                f"""╔══════════════════════════════════╗
║  ℹ️ **SOBRE O BOT**                ║
╚══════════════════════════════════╝

🕵️ **User Info Bot Pro v{BOT_VERSION}** — _{BOT_CODENAME}_

• 🔍 Busca local + 🌐 API Telegram
• 📡 Varredura automática + 🧵 Threads contínuas
• 👑 Detecção admins + 🚫 Registro bans
• 📜 Histórico paginado + 📤 Exportação
• 🆔 Auto-registro de usuários

⚡ Telethon asyncio | 💾 JSON persistente | 🛡️ Anti-flood

👨‍💻 **Edivaldo Silva** @Edkd1 | v{BOT_VERSION}""",
                parse_mode='md', buttons=voltar_button())

        elif data.startswith("profile_"):
            uid = data.replace("profile_", "")
            db = carregar_dados()
            if uid in db:
                await message.edit(formatar_perfil(db[uid]), parse_mode='md', buttons=[
                    [Button.inline("🌐 API", f"apilookup_{uid}".encode())],
                    [Button.inline("📜 Histórico", f"hist_{uid}_0".encode())],
                    [Button.inline("👑 Admin", f"gadmin_{uid}_0".encode()), Button.inline("🚫 Bans", f"gban_{uid}_0".encode())],
                    [Button.inline("📂 Grupos", f"gmember_{uid}_0".encode())],
                    [Button.inline("🔙 Menu", b"cmd_menu")]])
            else:
                await event.answer("❌ Não encontrado.")

        elif data.startswith("apilookup_"):
            uid = data.replace("apilookup_", "")
            await event.answer("🌐 Consultando...")
            dados_api = await consultar_telegram_api(uid)
            if dados_api:
                status = await verificar_status_em_grupos(int(uid))
                db = carregar_dados()
                if uid in db:
                    db[uid]["grupos_admin"] = [{"grupo": g["grupo"], "cargo": g["cargo"]} for g in status["admin_em"]]
                    db[uid]["grupos_banido"] = [{"grupo": g["grupo"]} for g in status["banido_de"]]
                    db[uid]["dados_api"] = dados_api
                    salvar_dados(db)
                await message.edit(formatar_perfil_api(dados_api), parse_mode='md', buttons=[
                    [Button.inline("👤 Perfil Completo", f"profile_{uid}".encode())],
                    [Button.inline("🔙 Menu", b"cmd_menu")]])
            else:
                await message.edit("❌ **Não foi possível consultar.**", parse_mode='md', buttons=[
                    [Button.inline("👤 Perfil Local", f"profile_{uid}".encode())],
                    [Button.inline("🔙 Menu", b"cmd_menu")]])

        elif data.startswith("apiview_"):
            uid = data.replace("apiview_", "")
            db = carregar_dados()
            if uid in db and "dados_api" in db[uid]:
                await message.edit(formatar_perfil_api(db[uid]["dados_api"]), parse_mode='md', buttons=[
                    [Button.inline("👤 Perfil", f"profile_{uid}".encode()), Button.inline("🔄 Atualizar", f"apilookup_{uid}".encode())],
                    [Button.inline("🔙 Menu", b"cmd_menu")]])
            else:
                await event.answer("Sem dados API. Use Consultar API.")

        elif data.startswith("gadmin_"):
            parts = data.split("_")
            uid, page = parts[1], int(parts[2]) if len(parts) > 2 else 0
            db = carregar_dados()
            if uid not in db:
                await event.answer("❌"); return
            lista = db[uid].get("grupos_admin", [])
            total = len(lista)
            total_pages = max(1, (total + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
            page = min(page, total_pages - 1)
            chunk = lista[page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE]
            text = f"👑 **Admin** — `{db[uid]['nome_atual']}`\nPág. {page+1}/{total_pages} | Total: **{total}**\n\n"
            for g in chunk:
                e = "👑" if g.get("cargo") == "Criador" else "🛡️"
                text += f"{e} **{g.get('grupo', '?')}** — _{g.get('cargo', 'Admin')}_\n"
            if not chunk: text += "_Nenhum._\n💡 _Use varredura ou API._"
            btns = paginar_buttons(f"gadmin_{uid}", page, total_pages)
            btns.insert(0, [Button.inline("👤 Perfil", f"profile_{uid}".encode())])
            await message.edit(text, parse_mode='md', buttons=btns)

        elif data.startswith("gban_"):
            parts = data.split("_")
            uid, page = parts[1], int(parts[2]) if len(parts) > 2 else 0
            db = carregar_dados()
            if uid not in db:
                await event.answer("❌"); return
            lista = db[uid].get("grupos_banido", [])
            total = len(lista)
            total_pages = max(1, (total + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
            page = min(page, total_pages - 1)
            chunk = lista[page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE]
            text = f"🚫 **Bans** — `{db[uid]['nome_atual']}`\nPág. {page+1}/{total_pages} | Total: **{total}**\n\n"
            for g in chunk:
                text += f"🚫 **{g.get('grupo', '?')}** — `{g.get('data', 'N/A')}`\n"
            if not chunk: text += "_Nenhum ban._"
            btns = paginar_buttons(f"gban_{uid}", page, total_pages)
            btns.insert(0, [Button.inline("👤 Perfil", f"profile_{uid}".encode())])
            await message.edit(text, parse_mode='md', buttons=btns)

        elif data.startswith("gmember_"):
            parts = data.split("_")
            uid, page = parts[1], int(parts[2]) if len(parts) > 2 else 0
            db = carregar_dados()
            if uid not in db:
                await event.answer("❌"); return
            lista = db[uid].get("grupos", [])
            total = len(lista)
            total_pages = max(1, (total + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
            page = min(page, total_pages - 1)
            chunk = lista[page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE]
            text = f"📂 **Grupos Membro** — `{db[uid]['nome_atual']}`\nPág. {page+1}/{total_pages} | Total: **{total}**\n\n"
            for g in chunk:
                text += f"📂 {g}\n"
            if not chunk: text += "_Nenhum._"
            btns = paginar_buttons(f"gmember_{uid}", page, total_pages)
            btns.insert(0, [Button.inline("👤 Perfil", f"profile_{uid}".encode())])
            await message.edit(text, parse_mode='md', buttons=btns)

        elif data.startswith("hist_"):
            parts = data.split("_")
            uid, page = parts[1], int(parts[2]) if len(parts) > 2 else 0
            db = carregar_dados()
            if uid not in db:
                await event.answer("❌"); return
            historico = list(reversed(db[uid].get("historico", [])))
            total = len(historico)
            total_pages = max(1, (total + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
            page = min(page, total_pages - 1)
            chunk = historico[page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE]
            text = f"📜 **Histórico** — `{db[uid]['nome_atual']}`\nPág. {page+1}/{total_pages} | Total: **{total}**\n\n"
            for h in chunk:
                emoji = "📛" if h.get("tipo") == "NOME" else "🆔"
                text += f"{emoji} `{h['data']}`\n   {h['de']} ➜ {h['para']}\n   📍 _{h.get('grupo', 'N/A')}_\n\n"
            if not chunk: text += "_Nenhum registro._"
            btns = paginar_buttons(f"hist_{uid}", page, total_pages)
            btns.insert(0, [Button.inline("👤 Perfil", f"profile_{uid}".encode())])
            await message.edit(text, parse_mode='md', buttons=btns)

        elif data == "noop":
            await event.answer()
        else:
            await event.answer("⚠️ Ação não reconhecida.")

        try: await event.answer()
        except: pass

    except Exception as e:
        log(f"❌ Callback error: {e}")
        try: await event.answer("❌ Erro interno.")
        except: pass

# ── Texto livre ──
@bot.on(events.NewMessage(func=lambda e: e.is_private and not e.text.startswith('/')))
async def text_handler(event):
    await registrar_interacao(event)
    chat_id = event.chat_id

    if chat_id in tg_search_pending:
        del tg_search_pending[chat_id]
        query = event.text.strip()
        await event.reply("🌐 _Consultando..._", parse_mode='md')
        dados_api = await consultar_telegram_api(query)
        if dados_api:
            uid = str(dados_api["id"])
            status = await verificar_status_em_grupos(dados_api["id"])
            db = carregar_dados()
            if uid in db:
                db[uid]["grupos_admin"] = [{"grupo": g["grupo"], "cargo": g["cargo"]} for g in status["admin_em"]]
                db[uid]["grupos_banido"] = [{"grupo": g["grupo"]} for g in status["banido_de"]]
                salvar_dados(db)
                await event.reply(formatar_perfil(db[uid]), parse_mode='md', buttons=[
                    [Button.inline("🌐 API", f"apiview_{uid}".encode())],
                    [Button.inline("📜 Hist", f"hist_{uid}_0".encode())],
                    [Button.inline("👑", f"gadmin_{uid}_0".encode()), Button.inline("🚫", f"gban_{uid}_0".encode())],
                    [Button.inline("🔙 Menu", b"cmd_menu")]])
            else:
                await event.reply(formatar_perfil_api(dados_api), parse_mode='md', buttons=voltar_button())
        else:
            await event.reply(f"❌ **Não encontrado** `{query}`", parse_mode='md', buttons=voltar_button())
        return

    if chat_id in search_pending:
        del search_pending[chat_id]
        query = event.text.strip()
        results = buscar_usuario(query)

        if not results:
            await event.reply("🔎 _Consultando API..._", parse_mode='md')
            dados_api = await consultar_telegram_api(query)
            if dados_api:
                uid = str(dados_api["id"])
                db = carregar_dados()
                if uid in db:
                    await event.reply(formatar_perfil(db[uid]), parse_mode='md', buttons=[
                        [Button.inline("🌐 API", f"apiview_{uid}".encode())],
                        [Button.inline("📜 Hist", f"hist_{uid}_0".encode())],
                        [Button.inline("🔙 Menu", b"cmd_menu")]])
                else:
                    await event.reply(formatar_perfil_api(dados_api), parse_mode='md', buttons=voltar_button())
            else:
                await event.reply(f"❌ **Nenhum resultado** `{query}`", parse_mode='md', buttons=voltar_button())
            return

        if len(results) == 1:
            uid = str(results[0]["id"])
            await event.reply(formatar_perfil(results[0]), parse_mode='md', buttons=[
                [Button.inline("🌐 API", f"apilookup_{uid}".encode())],
                [Button.inline("📜 Hist", f"hist_{uid}_0".encode())],
                [Button.inline("👑", f"gadmin_{uid}_0".encode()), Button.inline("🚫", f"gban_{uid}_0".encode())],
                [Button.inline("🔙 Menu", b"cmd_menu")]])
        else:
            text = f"🔍 **{len(results)} resultados** `{query}`:\n\n"
            btns = [[Button.inline(f"👤 {r['nome_atual']} | {r['username_atual']}"[:40], f"profile_{r['id']}".encode())] for r in results[:10]]
            btns.append([Button.inline("🔙 Menu", b"cmd_menu")])
            await event.reply(text, parse_mode='md', buttons=btns)
    else:
        sender = await event.get_sender()
        await event.reply("💡 Use o menu ou `/buscar termo`.", parse_mode='md', buttons=menu_principal_buttons(sender.id if sender else 0))

# ══════════════════════════════════════════════
# 🔁  VARREDURA AUTOMÁTICA
# ══════════════════════════════════════════════
async def auto_scanner():
    while True:
        await asyncio.sleep(SCAN_INTERVAL)
        log("🔄 Varredura automática iniciada")
        await executar_varredura()

# ══════════════════════════════════════════════
# 🚀  MAIN
# ══════════════════════════════════════════════
async def main():
    await user_client.start(PHONE)
    await bot.start(bot_token=BOT_TOKEN)

    log(f"🚀 User Info Bot Pro v{BOT_VERSION} ({BOT_CODENAME}) iniciado!")
    log("👨‍💻 Créditos: Edivaldo Silva @Edkd1")
    log(f"🔄 Varredura a cada {SCAN_INTERVAL // 60} min | 🧵 Threads a cada {THREAD_SCAN_INTERVAL // 60} min")
    log("📡 Executando primeira varredura...")

    await executar_varredura(notify_chat=OWNER_ID)
    asyncio.create_task(auto_scanner())
    asyncio.create_task(executar_threads_atualizacao())

    print("✅ Bot ativo! Use /start ou /buscar")
    await bot.run_until_disconnected()

if __name__ == "__main__":
    try:
        bot.loop.run_until_complete(main())
    except KeyboardInterrupt:
        print("\n👋 Bot finalizado com segurança!")
        log("Bot encerrado pelo usuário")
