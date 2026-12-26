# -*- coding: utf-8 -*-
"""Quiz savollari banki. Har qatorda: savol|TO'G'RI javob|xato|xato|xato."""
import random

UMUMIY = """
O‘zbekiston mustaqilligi qaysi yilda e’lon qilingan?|1991|1989|1993|1995
Dunyodagi eng uzun devor qaysi?|Buyuk Xitoy devori|Berlin devori|Hadrian devori|Ko‘hna Xiva devori
Yaponiya poytaxti?|Tokio|Osaka|Kioto|Seul
Fransiya poytaxti?|Parij|Lion|Marsel|Bryussel
Turkiya poytaxti?|Anqara|Istanbul|Izmir|Antaliya
Qozog‘iston poytaxti?|Astana|Olmaota|Chimkent|Bishkek
Tojikiston poytaxti?|Dushanbe|Xo‘jand|Bishkek|Ashxobod
Qirg‘iziston poytaxti?|Bishkek|O‘sh|Dushanbe|Astana
Avstraliya poytaxti?|Kanberra|Sidney|Melburn|Brisben
Kanada poytaxti?|Ottava|Toronto|Vankuver|Monreal
Misr poytaxti?|Qohira|Iskandariya|Riyod|Bag‘dod
Dunyodagi eng baland cho‘qqi?|Everest|Elbrus|Kilimanjaro|Monblan
Quyoshga eng yaqin sayyora?|Merkuriy|Venera|Yer|Mars
Qizil sayyora deb qaysi sayyora ataladi?|Mars|Venera|Yupiter|Saturn
Halqalari bilan mashhur sayyora?|Saturn|Mars|Merkuriy|Venera
Oltinning kimyoviy belgisi?|Au|Ag|Fe|Cu
Temirning kimyoviy belgisi?|Fe|Te|Tm|F
Havoda eng ko‘p uchraydigan gaz?|Azot|Kislorod|Karbonat angidrid|Vodorod
Odam tanasidagi eng katta organ?|Teri|Jigar|Yurak|O‘pka
Katta yoshli odamda nechta suyak bor?|206|180|250|300
Eng katta sutemizuvchi?|Ko‘k kit|Fil|Jirafa|Begemot
Quruqlikdagi eng tez hayvon?|Gepard|Sher|Ot|Bo‘ri
Alisher Navoiy qaysi yilda tug‘ilgan?|1441|1336|1483|1501
Amir Temur qaysi yilda tug‘ilgan?|1336|1441|1220|1405
Mirzo Ulug‘bek rasadxonasi qaysi shaharda?|Samarqand|Buxoro|Xiva|Toshkent
Ichan qal’a qaysi shaharda?|Xiva|Buxoro|Qo‘qon|Termiz
“Xamsa” muallifi bo‘lgan o‘zbek shoiri?|Alisher Navoiy|Bobur|Ogahiy|Muqimiy
“Boburnoma” muallifi?|Zahiriddin Muhammad Bobur|Alisher Navoiy|Abulg‘ozi Bahodirxon|Mirzo Ulug‘bek
Bir sutkada necha daqiqa bor?|1440|1240|1640|3600
Olimpiya o‘yinlari ramzida nechta halqa bor?|5|4|6|7
Futbolda bir jamoadan maydonda necha o‘yinchi bo‘ladi?|11|10|9|12
Shaxmat taxtasida nechta katak bor?|64|48|81|100
Kamalakda nechta asosiy rang sanaladi?|7|5|6|9
Eng katta materik?|Yevrosiyo|Afrika|Antarktida|Shimoliy Amerika
Eng kichik materik?|Avstraliya|Antarktida|Janubiy Amerika|Yevrosiyo
Orol dengizi qaysi davlatlar orasida?|O‘zbekiston va Qozog‘iston|O‘zbekiston va Tojikiston|Eron va Turkmaniston|Qozog‘iston va Xitoy
"""

IT = """
CPU nima?|Markaziy protsessor|Tezkor xotira|Videokarta|Qattiq disk
RAM nima?|Tezkor xotira|Doimiy xotira|Protsessor|Monitor
1 bayt necha bit?|8|4|16|10
Ikkilik sanoq tizimida qaysi raqamlar ishlatiladi?|0 va 1|1 va 2|0 dan 9 gacha|0 dan 7 gacha
Ikkilik 1010 o‘nlikda nechaga teng?|10|8|12|1010
CSS nima uchun ishlatiladi?|Sahifa dizayni uchun|Ma’lumotlar bazasi uchun|Server yoqish uchun|Virus tozalash uchun
Python’da ro‘yxat qaysi qavs bilan yoziladi?|[ ]|( )|{ }|< >
Python’da ekranga chiqarish funksiyasi?|print()|echo()|write()|show()
Python fayllarining kengaytmasi?|.py|.pt|.pn|.python
SQL nima uchun ishlatiladi?|Ma’lumotlar bazasi bilan ishlash|Rasm chizish|Video montaj|Tarmoq kabeli tayyorlash
HTTPS’dagi S nimani bildiradi?|Secure (himoyalangan)|Server|Speed|System
Windows’da nusxa olish tugmalari?|Ctrl+C|Ctrl+V|Ctrl+X|Ctrl+Z
Oxirgi amalni bekor qilish tugmalari?|Ctrl+Z|Ctrl+Y|Ctrl+S|Ctrl+P
Android qaysi yadro asosida qurilgan?|Linux|Windows NT|DOS|Symbian
iPhone’ning operatsion tizimi?|iOS|Android|Windows|HarmonyOS
Git nima?|Versiyalarni boshqarish tizimi|Matn muharriri|Brauzer|Antivirus
Wi-Fi nima?|Simsiz tarmoq|Kabel turi|Dastur tili|Xotira turi
URL nima?|Internetdagi manzil|Fayl hajmi|Parol turi|Ekran o‘lchami
Phishing nima?|Aldov orqali ma’lumot o‘g‘irlash|Tezlikni oshirish|Fayllarni siqish|Ekranni yozib olish
Kuchli parol qaysi?|Tq7#mL9!vR2x|12345678|password|telefon raqami
SSD nima?|Ma’lumot saqlash qurilmasi|Protsessor turi|Ovoz kartasi|Monitor turi
GPU nima?|Grafik protsessor|Tezkor xotira|Quvvat bloki|Tarmoq kartasi
JavaScript asosan qayerda ishlatiladi?|Veb-sahifalarni jonlantirishda|Printer ta’mirlashda|Kabel ulashda|Batareya quvvatlashda
Microsoft asoschilaridan biri?|Bill Gates|Steve Jobs|Mark Zuckerberg|Elon Musk
Apple asoschilaridan biri?|Steve Jobs|Bill Gates|Larry Page|Jeff Bezos
World Wide Web’ni kim ixtiro qilgan?|Tim Berners-Lee|Bill Gates|Linus Torvalds|Alan Turing
Linux yadrosini kim yaratgan?|Linus Torvalds|Dennis Ritchie|Guido van Rossum|James Gosling
Python tilini kim yaratgan?|Guido van Rossum|James Gosling|Linus Torvalds|Brendan Eich
Telegram asoschisi?|Pavel Durov|Mark Zuckerberg|Jan Koum|Jack Dorsey
API nima?|Dasturlar o‘zaro bog‘lanish interfeysi|Antivirus dasturi|Video formati|Klaviatura turi
Quyidagilardan qaysi biri rasm formati?|PNG|MP3|EXE|TXT
Quyidagilardan qaysi biri video formati?|MP4|DOCX|JPG|ZIP
1 gigabayt (ikkilik) necha megabayt?|1024|1000|512|2048
Bulutli saqlash nima?|Ma’lumotni internetdagi serverda saqlash|Fleshkada saqlash|Qog‘ozda saqlash|RAMda saqlash
Telegram botni qaysi bot orqali yaratiladi?|@BotFather|@BotMaker|@TelegramBot|@Creator
"""

KINO = """
“Titanik” filmining rejissyori?|Jeyms Kemeron|Stiven Spilberg|Kristofer Nolan|Ridli Skott
“Avatar” filmining rejissyori?|Jeyms Kemeron|Piter Jekson|Jorj Lukas|Maykl Bey
“Titanik”da Jek rolini kim o‘ynagan?|Leonardo DiKaprio|Bred Pitt|Tom Kruz|Jonni Depp
“Inception” filmining rejissyori?|Kristofer Nolan|Kventin Tarantino|Stiven Spilberg|Devid Fincher
“Yura davri bog‘i” rejissyori?|Stiven Spilberg|Jeyms Kemeron|Tim Berton|Piter Jekson
“Yulduzli urushlar” asoschisi?|Jorj Lukas|Stiven Spilberg|Jey Jey Abrams|Ridli Skott
“Uzuklar hukmdori” trilogiyasi rejissyori?|Piter Jekson|Jorj Lukas|Giyermo del Toro|Kristofer Nolan
Temir odam rolini kim o‘ynagan?|Robert Dauni kichik|Kris Evans|Kris Xemsvort|Mark Ruffalo
Kapitan Amerika rolini MCUda kim o‘ynagan?|Kris Evans|Kris Pratt|Kris Xemsvort|Rayan Reynolds
Tor rolini MCUda kim o‘ynagan?|Kris Xemsvort|Tom Xiddlston|Kris Evans|Jeremi Renner
Jek Sparrou rolini kim o‘ynagan?|Jonni Depp|Orlando Blum|Xavyer Bardem|Keanu Rivz
“Matritsa”da Neo rolini kim o‘ynagan?|Keanu Rivz|Uill Smit|Tom Kruz|Bred Pitt
Garri Potter rolini kim o‘ynagan?|Deniel Redkliff|Rupert Grint|Tom Felton|Elayja Vud
Frodo rolini kim o‘ynagan?|Elayja Vud|Deniel Redkliff|Shon Ostin|Orlando Blum
“Mission: Impossible”da bosh rol?|Tom Kruz|Tom Xenks|Metyu Demon|Jeyson Steytem
“Forrest Gamp”da bosh rol?|Tom Xenks|Tom Kruz|Robin Uilyams|Jim Kerri
Garri Potter qaysi maktabda o‘qiydi?|Xogvarts|Narniya|Shirmbaton|Oksford
Betmen qaysi shaharni himoya qiladi?|Gotem|Metropolis|Vakanda|Asgard
Supermen ishlaydigan shahar?|Metropolis|Gotem|Nyu-York|Star-Siti
Qora Pantera davlati?|Vakanda|Asgard|Zamunda|Latveriya
O‘rgimchak odamning haqiqiy ismi?|Piter Parker|Bryus Ueyn|Klark Kent|Toni Stark
Betmenning haqiqiy ismi?|Bryus Ueyn|Bryus Banner|Klark Kent|Barri Allen
Xalk odam holidagi ismi?|Bryus Banner|Bryus Ueyn|Stiv Rojers|Skott Leng
Marvel’da cheksizlik toshlarini yig‘gan yovuz?|Tanos|Loki|Joker|Magneto
“Sherlar qiroli” bosh qahramoni?|Simba|Mufasa|Skar|Timon
“Muzlik davri”da mamontning ismi?|Menni|Sid|Diego|Skrat
“Shrek” qanday mavjudot?|Ogr|Gnom|Troll|Ajdar
“Naruto” qaysi davlat animesi?|Yaponiya|Xitoy|Janubiy Koreya|AQSh
“Naruto”da bosh qahramonning orzusi?|Xokage bo‘lish|Qaroqchilar qiroli bo‘lish|Pokemon ustasi bo‘lish|Samuray bo‘lish
“One Piece” bosh qahramoni?|Luffi|Zoro|Ichigo|Goku
“Dragon Ball” bosh qahramoni?|Goku|Naruto|Levi|Luffi
“O‘tkan kunlar” romani muallifi?|Abdulla Qodiriy|Cho‘lpon|Oybek|G‘afur G‘ulom
“Shum bola” asari muallifi?|G‘afur G‘ulom|Abdulla Qahhor|Said Ahmad|Oybek
"""

MANTIQ = """
Bir kilogramm paxta va bir kilogramm temirning qaysi biri og‘ir?|Teng|Temir|Paxta|Hajmiga bog‘liq
Poygada ikkinchi o‘rindagini quvib o‘tsangiz, nechanchi bo‘lasiz?|Ikkinchi|Birinchi|Uchinchi|Oxirgi
Qaysi oyda 28 kun bor?|Barcha oylarda|Faqat fevralda|Faqat yanvarda|Hech qaysida
5 ta mashina 5 daqiqada 5 ta detal yasasa, 100 ta mashina 100 ta detalni necha daqiqada yasaydi?|5|100|20|1
Ko‘lda nilufar har kuni 2 baravar ko‘payib 30 kunda ko‘lni qoplaydi. Yarmini necha kunda qoplaydi?|29|15|20|28
Raketka va koptok 110 so‘m, raketka koptokdan 100 so‘m qimmat. Koptok necha so‘m?|5|10|15|1
Otamning o‘g‘li, lekin akam ham, ukam ham emas. U kim?|Men o‘zim|Amakim|Tog‘am|Jiyanim
Xonada 3 ta sham yonib turibdi, 1 tasi o‘chirildi. Oxirida nechta sham qoladi (yonganlari tugagach)?|1|3|2|0
Bir fermerda 17 ta qo‘y bor, 9 tasidan boshqasi qochdi. Nechta qoldi?|9|8|17|0
Dushanbadan 100 kun keyin haftaning qaysi kuni?|Chorshanba|Seshanba|Juma|Yakshanba
Soat 3:00 da mil orasidagi burchak?|90°|45°|180°|30°
Kubning nechta qirrasi bor?|12|6|8|10
Kubning nechta yog‘i bor?|6|4|8|12
Ketma-ketlikni davom ettiring: 1, 1, 2, 3, 5, 8, ...|13|11|12|16
Ketma-ketlikni davom ettiring: 2, 4, 8, 16, ...|32|24|20|64
Ketma-ketlikni davom ettiring: 1, 4, 9, 16, ...|25|20|24|36
Eng kichik tub son?|2|1|3|0
"""


def _parse(category, block):
    for line in block.strip().splitlines():
        parts = [p.strip() for p in line.split("|")]
        assert len(parts) == 5 and len(set(parts[1:])) == 4, line
        yield (category, *parts)


def _numbers(rng, answer, spread):
    wrong = set()
    while len(wrong) < 3:
        value = answer + rng.choice([-1, 1]) * rng.randint(1, spread)
        if value >= 0 and value != answer:
            wrong.add(value)
    return [str(answer), *map(str, sorted(wrong))]


def _generated():
    """Hisob-kitobli mantiq savollari: javoblari formula bilan chiqariladi. Har safar bir xil ro'yxat."""
    rng = random.Random(2026)
    seen = set()

    def make(text, answer, spread):
        if text not in seen:
            seen.add(text)
            yield ("Mantiq", text, *_numbers(rng, answer, spread))

    while len(seen) < 60:
        a, d = rng.randint(2, 40), rng.randint(3, 12)
        yield from make(f"Ketma-ketlikni davom ettiring: {a}, {a + d}, {a + 2 * d}, {a + 3 * d}, ...", a + 4 * d, 8)
    while len(seen) < 120:
        a, b = rng.randint(12, 39), rng.randint(3, 9)
        yield from make(f"{a} × {b} nechaga teng?", a * b, 12)
    while len(seen) < 170:
        percent, base = rng.choice([5, 10, 20, 25, 50]), rng.randint(2, 30) * 20
        yield from make(f"{base} ning {percent} foizi nechaga teng?", base * percent // 100, 15)
    while len(seen) < 220:
        x, a, k = rng.randint(3, 30), rng.randint(2, 50), rng.randint(2, 6)
        yield from make(f"{k}x + {a} = {k * x + a} bo‘lsa, x nechaga teng?", x, 6)


def all_questions():
    """(kategoriya, savol, to'g'ri, xato, xato, xato) ro'yxati."""
    out = []
    for category, block in (("Umumiy", UMUMIY), ("IT", IT), ("Kino", KINO), ("Mantiq", MANTIQ)):
        out.extend(_parse(category, block))
    out.extend(_generated())
    return out
