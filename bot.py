import os
import re
from decimal import Decimal
from getpass import getpass

from telegram.error import InvalidToken, TelegramError
from telegram.ext import Application, MessageHandler, filters

from bill import Notebook


HELP = (
    "Я посчитаю, кто кому должен. Пример для одной встречи:\n"
    "/bill Кафе — создать или открыть счёт\n"
    "/add Дима Антон Катя — добавить друзей\n"
    "/pay Дима 900 Пицца — разделить на всех\n"
    "/pay Антон 150 Кофе / Катя — только для Кати\n"
    "/list — список покупок\n"
    "/total — итоговые переводы"
)


def money(cents):
    return f"{cents // 100},{cents % 100:02d} ₽"


def record(bill, text):
    purchase, slash, names = text.partition("/")
    parts = purchase.split(maxsplit=2)
    if len(parts) != 3:
        raise ValueError("Укажите плательщика, сумму и покупку: Дима 900 Пицца")
    payer, amount, title = parts
    if not re.fullmatch(r"[0-9]{1,9}([.,][0-9]{1,2})?", amount):
        raise ValueError("Введите сумму в рублях, например 250 или 49,90.")
    cents = int(Decimal(amount.replace(",", ".")) * 100)
    members = names.split() if slash else None
    bill.add_expense(payer, cents, title, members)


def summary(bill, command):
    lines = ["Участники: " + ", ".join(bill.people)]
    if not bill.expenses:
        return "Покупок пока нет. Добавьте расход через /pay."
    if command == "/list":
        for item in bill.expenses:
            names = ", ".join(item.members)
            lines.append(f"{item.title} — {money(item.cents)}")
            lines.append(f"Платил(а): {item.payer}. Для кого: {names}")
    else:
        transfers = bill.transfers()
        for debtor, receiver, amount in transfers:
            lines.append(f"{debtor} → {receiver}: {money(amount)}")
        if not transfers:
            lines.append("Все в расчёте.")
    total = sum(item.cents for item in bill.expenses)
    lines.append("Всего потрачено: " + money(total))
    return "\n".join(lines)


def execute(book, command, value):
    if command == "/bill":
        book.select(value)
        return "Счёт открыт. Добавьте друзей через /add или расход через /pay."
    if not book.current:
        raise ValueError("Сначала создайте счёт. Например: /bill Кафе")
    bill = book.bills[book.current]
    if command == "/add":
        bill.add_people(value.split())
        return "Участники: " + ", ".join(bill.people)
    if command == "/pay":
        record(bill, value)
        return "Расход записан. " + bill.expenses[-1].title
    if command in ("/list", "/total"):
        return summary(bill, command)
    return HELP


async def message(update, context):
    msg = update.message
    text = " ".join((msg.text or "").split())
    command, _, value = text.partition(" ")
    try:
        book = Notebook(update.effective_user.id)
        reply = execute(book, command, value)
        if command in ("/bill", "/add", "/pay"):
            book.save()
        await msg.reply_text(f"Счёт «{book.current}»\n{reply}")
    except ValueError as error:
        await msg.reply_text(str(error))


if __name__ == "__main__":
    token = os.getenv("BOT_TOKEN") or getpass("Токен от BotFather: ")
    try:
        app = Application.builder().token(token.strip()).build()
        private = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
        app.add_handler(MessageHandler(private, message))
        print("Подключаюсь к Telegram. Для остановки нажмите Ctrl+C.")
        app.run_polling(bootstrap_retries=2)
    except InvalidToken:
        raise SystemExit("Неверный токен. Проверьте его в BotFather.")
    except TelegramError:
        raise SystemExit("Не удалось подключиться к Telegram.")
