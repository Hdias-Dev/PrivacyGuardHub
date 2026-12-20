"""Локальные вымышленные профили для макетов и тестовых данных."""
from dataclasses import dataclass
from datetime import date, timedelta
from secrets import choice, randbelow

# Фамилии подобраны без изменения окончания по роду.
COUNTRIES = {
    "Россия": ("Саша Вера Алексей Кирилл Марина Никита", "Мороз Ким Черных Долгих Седых Белых", "Москва Казань Томск Самара Пермь Иркутск"),
    "Беларусь": ("Илья Анна Глеб Нина Пётр Ольга", "Кравчук Ковалевич Маркевич Кулик Лис Гринь", "Минск Брест Гродно Витебск Гомель Пинск"),
    "Казахстан": ("Айгуль Арман Дана Алихан Алия Аян", "Аман Серік Әли Болат Нұрлан Мұрат", "Алматы Астана Шымкент Тараз Семей Актау"),
    "Украина": ("Софія Іван Олена Роман Ганна Максим", "Бондар Коваленко Кравчук Шевченко Бойко Ткач", "Київ Львів Дніпро Одеса Луцьк Харків"),
    "США": ("Evan Ava Jordan Emma Grace Sam", "Brooks Carter Reed Parker Woods Ellis", "Seattle Boston Chicago Portland Denver Austin"),
    "Канада": ("Alice Alexis Jamie Chloe Theo Henry", "Tremblay Wilson Taylor Roy Campbell Scott", "Ottawa Vancouver Toronto Montréal Edmonton Winnipeg"),
    "Великобритания": ("Finn Isla Noah Oliver Ava Mia", "Shaw Ward Edwards Green Bell Morgan", "London Manchester Leeds Glasgow Bristol York"),
    "Германия": ("Lena Elias Lina Ben Emma Felix", "Becker Fischer Koch Keller Braun Klein", "Hamburg Berlin Dresden Bonn München Bremen"),
    "Франция": ("Léo Camille Lucie Gabriel Jules Inès", "Martin Bernard Moreau Petit Laurent Robert", "Lyon Paris Bordeaux Nice Lille Nantes"),
    "Испания": ("Javier Ana Leo Marta Carmen Lucas", "López Ortega Torres Flores Moreno Castro", "Madrid Barcelona Valencia Zaragoza Granada Sevilla"),
    "Италия": ("Giulia Andrea Luca Sofia Elena Marco", "Rossi Costa Romano Conti Ricci Ferrari", "Roma Milano Genova Napoli Verona Torino"),
    "Польша": ("Jan Maria Piotr Zofia Julia Jakub", "Nowak Mazur Woźniak Wójcik Kaczmarek Dudek", "Warszawa Kraków Gdańsk Poznań Wrocław Toruń"),
    "Турция": ("Deniz Emre Elif Can Ece Selin", "Kaya Demir Yılmaz Şahin Aydın Kara", "İstanbul Ankara Bursa İzmir Antalya Adana"),
    "Япония": ("Ren Yui Aoi Hana Sora Haru", "Satō Suzuki Tanaka Takahashi Itō Watanabe", "Tokyo Osaka Kyoto Nagoya Kobe Sapporo"),
    "Бразилия": ("Lucas Ana Sofia João Julia Miguel", "Lima Silva Souza Alves Costa Santos", "Recife Curitiba Salvador Fortaleza Brasília Manaus"),
    "Австралия": ("Matilda Jack Ruby Oliver Olivia Ava", "Stewart Wilson Hughes King Smith Brown", "Perth Melbourne Sydney Brisbane Adelaide Canberra"),
}


@dataclass(frozen=True)
class Persona:
    """Синтетическая запись с согласованным возрастом."""
    name: str
    country: str
    city: str
    birthday: date
    age: int

    def summary(self) -> str:
        """Подготовить текст с явной пометкой о происхождении."""
        return (f"Вымышленный профиль\n{self.name}\n{self.birthday:%d.%m.%Y}\n"
                f"{self.city}, {self.country}\nВозраст в годах — {self.age}")


def generate(country: str, age: int | None = None, today: date | None = None) -> Persona:
    """Выбрать день в интервале полного возраста с учётом 29 февраля."""
    today = today or date.today()
    if country not in COUNTRIES:
        raise ValueError("Выберите страну из списка")
    if age is None:
        age = 18+randbelow(63)
    if type(age) is not int or not 18 <= age <= 100:
        raise ValueError("Укажите возраст от 18 до 100 лет или оставьте поле пустым")
    def boundary(years: int) -> date:
        try:
            return today.replace(year=today.year-years)
        except ValueError:
            return date(today.year-years,2,28)
    first, last = boundary(age+1)+timedelta(days=1), boundary(age)
    birthday = first+timedelta(days=randbelow((last-first).days+1))
    first_name, surname, city = (choice(s.split()) for s in COUNTRIES[country])
    return Persona(first_name+" "+surname,country,city,birthday,age)
