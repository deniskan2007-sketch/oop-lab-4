#! python3.11
import os
import re
import subprocess
import sys
from decimal import Decimal
from getpass import getpass

from telegram import ReplyKeyboardMarkup
from telegram.error import Conflict, InvalidToken, TelegramError
from telegram.ext import Application, MessageHandler, filters

sys.dont_write_bytecode = True
from bill import Expense, Notebook


HELP = (
    "Я посчитаю, кто кому должен. Начните с кнопки «Мои счета».\n"
    "Нажмите «Записать расход» и следуйте подсказкам.\n"
    "Команды для быстрой записи сразу сохраняют расход:\n"
    "/bill Кафе — создать или открыть счёт\n"
    "/add Дима Антон Катя — добавить друзей\n"
    "/pay Дима 900 Пицца — разделить на всех\n"
    "/pay Антон 150 Кофе / Катя — только для Кати\n"
    "/list — список покупок\n"
    "/total — итоговые переводы\n"
    "/split — изменить участников последней покупки\n"
    "/undo — отменить последний расход"
)

BUTTONS = {
    "Мои счета": "/bill", "Добавить друзей": "/add",
    "Записать расход": "/pay", "Список покупок": "/list",
    "Кто кому должен": "/total", "Отменить расход": "/undo",
    "Исправить последнюю покупку": "/split"
}
labels = list(BUTTONS)
MENU = ReplyKeyboardMarkup([labels[:2], labels[2:4], labels[4:6],
                            labels[6:]],
                           resize_keyboard=True)

PROMPTS = {
    "/bill": "Введите название нового или сохранённого счёта.",
    "/add": "Введите имена через пробел. Например: Дима Антон Катя",
    "/undo": "Чтобы удалить последнюю запись, отправьте «да»."
}


def money(cents):
    return f"{cents // 100},{cents % 100:02d} ₽"


def parse_amount(amount):
    if not re.fullmatch(r"[0-9]{1,9}([.,][0-9]{1,2})?", amount):
        raise ValueError("Введите сумму в рублях, например 250 или 49,90.")
    cents = int(Decimal(amount.replace(",", ".")) * 100)
    if cents == 0:
        raise ValueError("Сумма должна быть больше нуля.")
    return cents


def record(bill, text):
    purchase, slash, names = text.partition("/")
    parts = purchase.strip().split(maxsplit=2)
    if len(parts) != 3:
        raise ValueError("Введите имя, сумму и покупку: Дима 900 Пицца")
    payer, amount, title = parts
    cents = parse_amount(amount)
    members = names.split() if slash else None
    bill.add_expense(payer, cents, title, members)


def summary(bill, command):
    lines = ["Участники: " + ", ".join(bill.people)]
    if not bill.people:
        return "Нажмите «Добавить друзей» и введите имена."
    if not bill.expenses:
        return lines[0] + "\nПокупок пока нет. Нажмите «Записать расход»."
    if command == "/list":
        for item in bill.expenses:
            names = ", ".join(item.members)
            lines.append(f"{item.title} — {money(item.cents)}")
            lines.append(f"Оплата: {item.payer}. Для кого: {names}")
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
        bill = book.bills[book.current]
        if not bill.people:
            return "Счёт открыт. Нажмите «Добавить друзей»."
        return "Участники: " + ", ".join(bill.people)
    bill = book.bills[book.current]
    if command == "/add":
        bill.add_people(value.split())
        return "Участники: " + ", ".join(bill.people)
    if command == "/pay":
        record(bill, value)
        item = bill.expenses[-1]
        return f"Записано: {item.title} — {money(item.cents)}."
    if command == "/undo":
        if not bill.expenses:
            raise ValueError("Нет расходов для отмены.")
        if value.lower() != "да":
            return "Запись оставлена без изменений."
        return "Удалён расход: " + bill.expenses.pop().title
    return summary(bill, command)


def keyboard(state):
    if "step" not in state:
        return MENU
    rows = []
    step = state["step"]
    if step in ("payer", "members"):
        names = state["people"]
        if step == "members":
            rows.append(["На всех"])
            names = ["+ " + n if n in state["chosen"] else n for n in names]
        for i in range(0, len(names), 2):
            rows.append(names[i:i + 2])
        if step == "members":
            rows.append(["Готово"])
    if step == "confirm":
        rows.append(["Сохранить", "Изменить выбор"])
    rows.append(["Отмена"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


def choose(state):
    state["step"] = "members"
    selected = ", ".join(state["chosen"]) or "пока никто"
    return (f"{state['title']} — {money(state['cents'])}\n"
            f"Кто участвует в расходе? Выбрано: {selected}.\n"
            "Нажмите «На всех» или отметьте имена и нажмите «Готово».")


def start_entry(bill, state, edit):
    if not bill.people:
        return "Сначала нажмите «Добавить друзей»."
    if edit and not bill.expenses:
        return "Нет покупок для исправления."
    state.update(people=bill.people, chosen=[], edit=edit)
    if edit:
        item = bill.expenses[-1]
        state.update(payer=item.payer, title=item.title, cents=item.cents)
        return choose(state)
    state["step"] = "payer"
    return "Кто заплатил? Нажмите на имя плательщика."


def entry(book, state, text):
    bill = book.bills[book.current]
    step = state["step"]
    if step == "payer":
        if text.lower().startswith("на "):
            return "Сначала выберите имя того, кто заплатил."
        state["payer"] = bill.find(text)
        state["step"] = "amount"
        return "Сколько заплатили? Введите только сумму, например 800."
    if step == "amount":
        state["cents"] = parse_amount(text)
        state["step"] = "title"
        return "Что купили? Напишите название, например Роллы."
    if step == "title":
        if not text:
            return "Введите название покупки."
        state["title"] = text
        return choose(state)

    chosen = state["chosen"]
    if step == "members":
        if text == "На всех":
            chosen[:] = bill.people
        elif text != "Готово":
            name = bill.find(text.removeprefix("+ "))
            if name in chosen:
                chosen.remove(name)
            else:
                chosen.append(name)
            return choose(state)
        if not chosen:
            return "Сначала выберите хотя бы одного человека."
        state["step"] = "confirm"

    if text == "Изменить выбор":
        chosen.clear()
        return choose(state)
    item = Expense(state["payer"], state["cents"], state["title"], chosen)
    lines = [f"{item.title} — {money(item.cents)}", f"Оплата: {item.payer}"]
    for name, part in item.shares().items():
        lines.append(f"{name}: {money(part)}")
    if text != "Сохранить":
        lines.append("Проверьте доли и нажмите «Сохранить».")
        return "\n".join(lines)
    if state["edit"]:
        bill.expenses[-1] = item
    else:
        bill.expenses.append(item)
    book.save()
    state.clear()
    return "Сохранено.\n" + "\n".join(lines)


def answer(book, state, text):
    if text in ("Отмена", "/cancel"):
        state.clear()
        return "Ввод отменён. Счёт не изменился."
    if "step" in state and not text.startswith("/"):
        return entry(book, state, text)
    text = BUTTONS.get(text, text)
    command, _, value = text.partition(" ")
    if text.startswith("/"):
        state.clear()
        if command in ("/start", "/help"):
            return HELP
        if command not in BUTTONS.values():
            return "Неизвестная команда. Нажмите /help."
        if command != "/bill" and not book.current:
            return "Сначала нажмите «Мои счета» и введите название."
        if command == "/split" or (command == "/pay" and not value):
            return start_entry(book.bills[book.current], state,
                               command == "/split")
        if command == "/pay" and not book.bills[book.current].people:
            return "Сначала нажмите «Добавить друзей»."
        if command in PROMPTS and not value:
            prompt = PROMPTS[command]
            if command == "/bill" and book.bills:
                prompt += "\nВаши счета: " + ", ".join(book.bills)
            if command == "/undo":
                items = book.bills[book.current].expenses
                if not items:
                    return "Нет расходов для отмены."
                prompt += f"\n{items[-1].title} — {money(items[-1].cents)}"
            state["command"] = command
            return prompt
    elif "command" in state:
        command = state["command"]
        value = text
    else:
        return "Для новой покупки нажмите «Записать расход»."

    reply = execute(book, command, value)
    if command in ("/bill", "/add", "/pay", "/undo"):
        book.save()
    state.clear()
    return reply


async def message(update, context):
    msg = update.message
    text = " ".join((msg.text or "").split())
    try:
        book = Notebook(update.effective_user.id)
        reply = answer(book, context.user_data, text)
        if book.current:
            reply = f"Счёт «{book.current}»\n{reply}"
    except ValueError as error:
        reply = str(error)
    except OSError:
        reply = "Ошибка доступа к файлу счёта. Попробуйте ещё раз."
    try:
        keys = keyboard(context.user_data)
        for i in range(0, len(reply), 4000):
            await msg.reply_text(reply[i:i + 4000], reply_markup=keys)
    except TelegramError:
        print("Ответ не доставлен. Проверьте покупки через /list.")


def clipboard_text():
    shell = os.path.join(os.environ["SystemRoot"], "System32",
                         "WindowsPowerShell", "v1.0", "powershell.exe")
    command = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
    command += "Get-Clipboard -Raw"
    return subprocess.check_output(
        [shell, "-NoProfile", "-NonInteractive", "-Command", command],
        encoding="utf-8", stderr=subprocess.DEVNULL, timeout=8
    )


def read_token(token):
    while True:
        if not token:
            print("Скопируйте токен или одно сообщение с ним из BotFather.")
            token = getpass("Enter — взять из буфера обмена. Ввод скрыт: ")
            if token in ("", "\x16") and sys.platform == "win32":
                try:
                    token = clipboard_text()
                except (OSError, subprocess.SubprocessError):
                    print("Вставьте токен правой кнопкой мыши.")
                    token = ""
                    continue
        token = re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", token).strip()
        keys = set(re.findall(r"[0-9]+:[A-Za-z0-9_-]{20,}", token))
        if len(keys) == 1:
            return keys.pop()
        if keys:
            print("Найдено несколько токенов. Скопируйте один.")
        else:
            print("Токен не найден. Скопируйте его с цифрами до двоеточия.")
        token = ""


async def connected(app):
    print(f"Токен принят. Откройте https://t.me/{app.bot.username}")
    print("Отправьте /start в личный чат. Для остановки нажмите Ctrl+C.")


async def on_error(update, context):
    if isinstance(context.error, Conflict):
        print("Уже запущена другая копия бота. Закройте её.")
        context.application.stop_running()
    else:
        print("Ошибка Telegram:", type(context.error).__name__)


def run(token):
    app = Application.builder().token(token).post_init(connected).build()
    private = filters.ChatType.PRIVATE & filters.UpdateType.MESSAGE
    app.add_handler(MessageHandler(private, message))
    app.add_error_handler(on_error)
    print("Подключаюсь к Telegram…")
    app.run_polling(allowed_updates=["message"], bootstrap_retries=2,
                    close_loop=False)


if __name__ == "__main__":
    token = os.getenv("BOT_TOKEN", "")
    while True:
        try:
            run(read_token(token))
            break
        except InvalidToken:
            print("Telegram отклонил токен. Попробуйте ещё раз.")
            token = ""
        except TelegramError as error:
            print("Не удалось подключиться:", type(error).__name__)
            input("Нажмите Enter, чтобы закрыть окно.")
            break
        except (KeyboardInterrupt, EOFError):
            break
