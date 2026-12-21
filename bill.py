import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


DATA = Path(__file__).with_name("data")


@dataclass
class Expense:
    payer: str
    cents: int
    title: str
    members: list

    def shares(self):
        # Оставшиеся копейки раздаём по одной в порядке списка.
        part, extra = divmod(self.cents, len(self.members))
        result = {}
        for i, name in enumerate(self.members):
            result[name] = part
            if i < extra:
                result[name] += 1
        return result


@dataclass
class Bill:
    people: list = field(default_factory=list)
    expenses: list = field(default_factory=list)

    def add_people(self, names):
        if not names or any(len(name) > 24 or "/" in name for name in names):
            raise ValueError("Введите имена через пробел, например Антон Дима.")
        all_names = self.people + names
        if len(set(name.lower() for name in all_names)) < len(all_names):
            raise ValueError("Имена повторяются. Используйте разные имена.")
        self.people.extend(names)

    def find(self, name):
        for person in self.people:
            if person.lower() == name.lower():
                return person
        raise ValueError(f"В этом счёте нет участника «{name}».")

    def add_expense(self, payer, cents, title, names=None):
        payer = self.find(payer)
        if cents <= 0 or not title:
            raise ValueError("Укажите положительную сумму и название.")
        if names is None:
            members = self.people.copy()
        else:
            members = [self.find(name) for name in names]
        if not members or len(members) != len(set(members)):
            raise ValueError("Укажите участников расхода без повторов.")
        self.expenses.append(Expense(payer, cents, title, members))

    def balances(self):
        balance = {name: 0 for name in self.people}
        for item in self.expenses:
            balance[item.payer] += item.cents
            for name, share in item.shares().items():
                balance[name] -= share
        return balance

    def transfers(self):
        balance = self.balances()
        result = []
        # Отрицательный остаток — долг, положительный — сумма к возврату.
        for debtor in self.people:
            if balance[debtor] >= 0:
                continue
            for receiver in self.people:
                if balance[receiver] <= 0:
                    continue
                amount = min(-balance[debtor], balance[receiver])
                result.append((debtor, receiver, amount))
                balance[debtor] += amount
                balance[receiver] -= amount
                if balance[debtor] == 0:
                    break
        return result


class Notebook:
    def __init__(self, user_id):
        self.file = DATA / f"{user_id}.json"
        self.current = ""
        self.bills = {}
        if self.file.exists():
            data = json.loads(self.file.read_text(encoding="utf-8"))
            self.current = data["current"]
            for name, info in data["bills"].items():
                items = [Expense(**row) for row in info["expenses"]]
                self.bills[name] = Bill(info["people"], items)

    def select(self, name):
        if not name or len(name) > 40:
            raise ValueError("Название счёта должно содержать от 1 до 40 букв.")
        for saved in self.bills:
            if name.lower() == saved.lower():
                self.current = saved
                return
        self.bills[name] = Bill()
        self.current = name

    def save(self):
        DATA.mkdir(exist_ok=True)
        bills = {key: asdict(bill) for key, bill in self.bills.items()}
        text = json.dumps({"current": self.current, "bills": bills},
                          ensure_ascii=False)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(text, encoding="utf-8")
        temp.replace(self.file)
