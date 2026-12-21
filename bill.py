from dataclasses import dataclass, field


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
