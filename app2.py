from flask import Flask, jsonify
import sqlite3
import re
import threading
from datetime import datetime

from telegram import Update
from telegram.ext import ApplicationBuilder, MessageHandler, filters, ContextTypes

TELEGRAM_TOKEN = "8759729430:AAFuvFcBl7OdXHJJCbPuSauJzoDhnsEjh5I"

app = Flask(__name__)

# =========================
# DATABASE
# =========================
def get_conn():
    return sqlite3.connect("database.db")

def init_db():
    conn = get_conn()
    cursor = conn.cursor()

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY,
        nome TEXT,
        email TEXT,
        senha TEXT
    )
    """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS gastos (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        descricao TEXT,
        valor REAL,
        tipo TEXT,
        data TEXT
    )
    """)

    conn.commit()
    conn.close()

init_db()

# =========================
# ZERAR PLANILHA
# =========================
def zerar_dados(user_id):
    conn = get_conn()
    cursor = conn.cursor()

    cursor.execute("DELETE FROM gastos WHERE user_id = ?", (user_id,))
    conn.commit()
    conn.close()

    return "🗑️ Planilha zerada com sucesso!"

# =========================
# PLANILHA COMPLETA (AGRUPADA)
# =========================
def gerar_planilha_texto(user_id):
    conn = get_conn()
    cursor = conn.cursor()

    cursor.execute("""
    SELECT descricao, tipo, SUM(valor)
    FROM gastos
    WHERE user_id = ?
    GROUP BY descricao, tipo
    """, (user_id,))

    dados = cursor.fetchall()
    conn.close()

    if not dados:
        return "📭 Nenhum registro encontrado."

    entradas = 0
    saidas = 0
    linhas = []

    for desc, tipo, valor in dados:
        if tipo == "entrada":
            entradas += valor
            linhas.append(f"🟢 {desc} +R${valor}")
        else:
            saidas += valor
            linhas.append(f"🔴 {desc} -R${valor}")

    saldo = entradas - saidas

    texto = "📊 PLANILHA GERAL\n\n"
    texto += "\n".join(linhas)
    texto += "\n\n──────────────\n"
    texto += f"💰 Entradas: R${entradas}\n"
    texto += f"💸 Saídas: R${saidas}\n"
    texto += f"📈 Saldo: R${saldo}"

    return texto

# =========================
# PLANILHA DO MÊS (AGRUPADA)
# =========================
def gerar_planilha_mes(user_id):
    conn = get_conn()
    cursor = conn.cursor()

    mes_atual = datetime.now().strftime("%Y-%m")

    cursor.execute("""
    SELECT descricao, tipo, SUM(valor)
    FROM gastos
    WHERE user_id = ? AND data LIKE ?
    GROUP BY descricao, tipo
    """, (user_id, f"{mes_atual}%"))

    dados = cursor.fetchall()
    conn.close()

    if not dados:
        return "📭 Nenhum registro esse mês."

    entradas = 0
    saidas = 0
    linhas = []

    for desc, tipo, valor in dados:
        if tipo == "entrada":
            entradas += valor
            linhas.append(f"🟢 {desc} +R${valor}")
        else:
            saidas += valor
            linhas.append(f"🔴 {desc} -R${valor}")

    saldo = entradas - saidas

    texto = f"📅 PLANILHA DE {mes_atual}\n\n"
    texto += "\n".join(linhas)
    texto += "\n\n──────────────\n"
    texto += f"💰 Entradas: R${entradas}\n"
    texto += f"💸 Saídas: R${saidas}\n"
    texto += f"📈 Saldo: R${saldo}"

    return texto

# =========================
# USUÁRIO AUTOMÁTICO
# =========================
def criar_usuario_se_nao_existir(user_id, nome):
    conn = get_conn()
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM users WHERE id = ?", (user_id,))
    user = cursor.fetchone()

    if not user:
        cursor.execute(
            "INSERT INTO users (id, nome, email, senha) VALUES (?, ?, ?, ?)",
            (user_id, nome, f"telegram_{user_id}", "")
        )
        conn.commit()

    conn.close()

# =========================
# LÓGICA PRINCIPAL
# =========================
def processar_mensagem(msg, user_id):
    conn = get_conn()
    cursor = conn.cursor()

    msg = msg.lower().strip()
    partes = msg.split()

    mapa = {
        "gastei": "saida",
        "paguei": "saida",
        "comprei": "saida",
        "ganhei": "entrada",
        "recebi": "entrada"
    }

    # RESUMO
    if "resumo" in msg:
        cursor.execute("""
        SELECT tipo, SUM(valor)
        FROM gastos
        WHERE user_id = ?
        GROUP BY tipo
        """, (user_id,))

        dados = cursor.fetchall()

        entradas = 0
        saidas = 0

        for tipo_db, valor_db in dados:
            if tipo_db == "entrada":
                entradas = valor_db or 0
            else:
                saidas = valor_db or 0

        saldo = entradas - saidas
        conn.close()

        return f"""📊 RESUMO:
Entradas: R${entradas}
Saídas: R${saidas}
Saldo: R${saldo}"""

    # PLANILHA MES
    elif "planilha mes" in msg:
        conn.close()
        return gerar_planilha_mes(user_id)

    # PLANILHA GERAL
    elif "planilha" in msg:
        conn.close()
        return gerar_planilha_texto(user_id)

    # ZERAR
    elif msg == "zerar confirmar":
        conn.close()
        return zerar_dados(user_id)

    elif "zerar" in msg:
        conn.close()
        return "⚠️ Digite 'zerar confirmar' para apagar tudo."

    # REGISTRO
    elif len(partes) >= 2:
        tipo_natural = partes[0]
        tipo = mapa.get(tipo_natural, tipo_natural)

        try:
            valor = float(re.findall(r'\d+\.?\d*', partes[1])[0])
        except IndexError:
            conn.close()
            return "❌ Valor inválido"

        descricao = " ".join(partes[2:]) if len(partes) > 2 else "Sem descrição"

        if tipo in ["entrada", "saida"]:
            data_atual = datetime.now().strftime("%Y-%m-%d")

            cursor.execute(
                "INSERT INTO gastos (user_id, descricao, valor, tipo, data) VALUES (?, ?, ?, ?, ?)",
                (user_id, descricao, valor, tipo, data_atual)
            )
            conn.commit()
            conn.close()

            emoji = "💰" if tipo == "entrada" else "💸"
            return f"{emoji} {tipo.capitalize()}: {descricao} - R${valor}"

        else:
            conn.close()
            return "❌ Tipo inválido!"

    else:
        conn.close()
        return "Use: gastei 50 mercado | recebi 2000 salario | resumo | planilha | planilha mes | zerar"

# =========================
# TELEGRAM BOT
# =========================
async def responder(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message.text

    if not msg:
        await update.message.reply_text("❌ Mensagem vazia")
        return

    user_id = update.message.chat_id
    nome = update.message.from_user.first_name

    criar_usuario_se_nao_existir(user_id, nome)

    resposta = processar_mensagem(msg, user_id)

    await update.message.reply_text(resposta)

def iniciar_telegram():
    print("🤖 Telegram rodando...")

    app_telegram = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    app_telegram.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, responder)
    )

    app_telegram.run_polling()

# =========================
# FLASK
# =========================
@app.route("/")
def home():
    return jsonify({"status": "ok", "msg": "API rodando 🚀"})

# =========================
# START
# =========================
if __name__ == "__main__":
    print("🚀 Iniciando sistema...")

    # THREAD CORRIGIDA (ESTÁVEL)
    threading.Thread(target=iniciar_telegram, daemon=True).start()

    app.run(host="0.0.0.0", port=5000, debug=False)