"""Bangladesh: 8 divisions, 64 districts and the busy commercial areas of the larger cities.

Each entry is (English name, Bangla name). Order inside a list is rough commercial
importance, so a plan that can only use the first few areas picks the busiest ones.
"""

DIVISIONS = [
    ("Dhaka", "ঢাকা", [
        ("Dhaka", "ঢাকা"), ("Gazipur", "গাজীপুর"), ("Narayanganj", "নারায়ণগঞ্জ"), ("Narsingdi", "নরসিংদী"),
        ("Tangail", "টাঙ্গাইল"), ("Munshiganj", "মুন্সিগঞ্জ"), ("Manikganj", "মানিকগঞ্জ"), ("Faridpur", "ফরিদপুর"),
        ("Kishoreganj", "কিশোরগঞ্জ"), ("Madaripur", "মাদারীপুর"), ("Gopalganj", "গোপালগঞ্জ"),
        ("Rajbari", "রাজবাড়ী"), ("Shariatpur", "শরীয়তপুর"),
    ]),
    ("Chattogram", "চট্টগ্রাম", [
        ("Chattogram", "চট্টগ্রাম"), ("Cumilla", "কুমিল্লা"), ("Cox's Bazar", "কক্সবাজার"), ("Noakhali", "নোয়াখালী"),
        ("Feni", "ফেনী"), ("Brahmanbaria", "ব্রাহ্মণবাড়িয়া"), ("Chandpur", "চাঁদপুর"), ("Lakshmipur", "লক্ষ্মীপুর"),
        ("Rangamati", "রাঙ্গামাটি"), ("Khagrachhari", "খাগড়াছড়ি"), ("Bandarban", "বান্দরবান"),
    ]),
    ("Khulna", "খুলনা", [
        ("Khulna", "খুলনা"), ("Jashore", "যশোর"), ("Kushtia", "কুষ্টিয়া"), ("Satkhira", "সাতক্ষীরা"),
        ("Bagerhat", "বাগেরহাট"), ("Jhenaidah", "ঝিনাইদহ"), ("Chuadanga", "চুয়াডাঙ্গা"), ("Magura", "মাগুরা"),
        ("Narail", "নড়াইল"), ("Meherpur", "মেহেরপুর"),
    ]),
    ("Rajshahi", "রাজশাহী", [
        ("Rajshahi", "রাজশাহী"), ("Bogura", "বগুড়া"), ("Pabna", "পাবনা"), ("Sirajganj", "সিরাজগঞ্জ"),
        ("Natore", "নাটোর"), ("Naogaon", "নওগাঁ"), ("Chapainawabganj", "চাঁপাইনবাবগঞ্জ"), ("Joypurhat", "জয়পুরহাট"),
    ]),
    ("Sylhet", "সিলেট", [
        ("Sylhet", "সিলেট"), ("Moulvibazar", "মৌলভীবাজার"), ("Habiganj", "হবিগঞ্জ"), ("Sunamganj", "সুনামগঞ্জ"),
    ]),
    ("Barishal", "বরিশাল", [
        ("Barishal", "বরিশাল"), ("Patuakhali", "পটুয়াখালী"), ("Bhola", "ভোলা"), ("Pirojpur", "পিরোজপুর"),
        ("Jhalokati", "ঝালকাঠি"), ("Barguna", "বরগুনা"),
    ]),
    ("Rangpur", "রংপুর", [
        ("Rangpur", "রংপুর"), ("Dinajpur", "দিনাজপুর"), ("Gaibandha", "গাইবান্ধা"), ("Kurigram", "কুড়িগ্রাম"),
        ("Nilphamari", "নীলফামারী"), ("Thakurgaon", "ঠাকুরগাঁও"), ("Lalmonirhat", "লালমনিরহাট"),
        ("Panchagarh", "পঞ্চগড়"),
    ]),
    ("Mymensingh", "ময়মনসিংহ", [
        ("Mymensingh", "ময়মনসিংহ"), ("Jamalpur", "জামালপুর"), ("Netrokona", "নেত্রকোনা"), ("Sherpur", "শেরপুর"),
    ]),
]

# District -> busy commercial areas (thanas, markets, business districts).
AREAS = {
    "Dhaka": [
        ("Motijheel", "মতিঝিল"), ("Mirpur", "মিরপুর"), ("Uttara", "উত্তরা"), ("Gulshan", "গুলশান"),
        ("Banani", "বনানী"), ("Dhanmondi", "ধানমন্ডি"), ("Mohammadpur", "মোহাম্মদপুর"), ("Tejgaon", "তেজগাঁও"),
        ("Farmgate", "ফার্মগেট"), ("Mitford", "মিটফোর্ড"), ("Old Dhaka", "পুরান ঢাকা"), ("Badda", "বাড্ডা"),
        ("Rampura", "রামপুরা"), ("Malibagh", "মালিবাগ"), ("Shyamoli", "শ্যামলী"), ("Karwan Bazar", "কারওয়ান বাজার"),
        ("Paltan", "পল্টন"), ("Jatrabari", "যাত্রাবাড়ী"), ("Demra", "ডেমরা"), ("Khilgaon", "খিলগাঁও"),
        ("Bashundhara", "বসুন্ধরা"), ("Mohakhali", "মহাখালী"), ("Lalbagh", "লালবাগ"), ("Azimpur", "আজিমপুর"),
        ("Pallabi", "পল্লবী"), ("Kafrul", "কাফরুল"), ("Savar", "সাভার"), ("Keraniganj", "কেরানীগঞ্জ"),
    ],
    "Chattogram": [
        ("Agrabad", "আগ্রাবাদ"), ("GEC Circle", "জিইসি মোড়"), ("Khulshi", "খুলশী"), ("Halishahar", "হালিশহর"),
        ("Pahartali", "পাহাড়তলী"), ("Nasirabad", "নাসিরাবাদ"), ("Chawkbazar", "চকবাজার"), ("Kotwali", "কোতোয়ালী"),
        ("Patenga", "পতেঙ্গা"), ("Bayezid", "বায়েজিদ"), ("Panchlaish", "পাঁচলাইশ"), ("Double Mooring", "ডবলমুরিং"),
        ("Bakalia", "বাকলিয়া"), ("Chandgaon", "চান্দগাঁও"), ("Muradpur", "মুরাদপুর"), ("Sitakunda", "সীতাকুণ্ড"),
    ],
    "Gazipur": [
        ("Tongi", "টঙ্গী"), ("Joydebpur", "জয়দেবপুর"), ("Konabari", "কোনাবাড়ী"), ("Chandana", "চন্দনা"),
        ("Kaliakair", "কালিয়াকৈর"), ("Sreepur", "শ্রীপুর"), ("Kaliganj", "কালীগঞ্জ"), ("Kapasia", "কাপাসিয়া"),
    ],
    "Narayanganj": [
        ("Narayanganj Sadar", "নারায়ণগঞ্জ সদর"), ("Siddhirganj", "সিদ্ধিরগঞ্জ"), ("Fatullah", "ফতুল্লা"),
        ("Bandar", "বন্দর"), ("Rupganj", "রূপগঞ্জ"), ("Sonargaon", "সোনারগাঁও"), ("Araihazar", "আড়াইহাজার"),
    ],
    "Khulna": [
        ("Sonadanga", "সোনাডাঙ্গা"), ("Khalishpur", "খালিশপুর"), ("Daulatpur", "দৌলতপুর"), ("Boyra", "বয়রা"),
        ("Shibbari", "শিববাড়ী"), ("Gollamari", "গল্লামারী"), ("Rupsha", "রূপসা"),
    ],
    "Rajshahi": [
        ("Shaheb Bazar", "সাহেব বাজার"), ("Boalia", "বোয়ালিয়া"), ("Motihar", "মতিহার"), ("Rajpara", "রাজপাড়া"),
        ("Uposhohor", "উপশহর"), ("Binodpur", "বিনোদপুর"), ("Kashiadanga", "কাশিয়াডাঙ্গা"),
    ],
    "Sylhet": [
        ("Zindabazar", "জিন্দাবাজার"), ("Ambarkhana", "আম্বরখানা"), ("Subid Bazar", "সুবিদবাজার"),
        ("Bandar Bazar", "বন্দরবাজার"), ("Uposhohor", "উপশহর"), ("Tilagor", "টিলাগড়"), ("Mirabazar", "মিরাবাজার"),
        ("Jalalabad", "জালালাবাদ"), ("Shibganj", "শিবগঞ্জ"),
    ],
    "Barishal": [
        ("Sadar Road", "সদর রোড"), ("Nathullabad", "নথুল্লাবাদ"), ("Rupatali", "রূপাতলী"), ("Kawnia", "কাউনিয়া"),
        ("Chawk Bazar", "চকবাজার"),
    ],
    "Rangpur": [
        ("Jahaj Company Mor", "জাহাজ কোম্পানি মোড়"), ("Modern Mor", "মডার্ন মোড়"), ("Station Road", "স্টেশন রোড"),
        ("Dhap", "ধাপ"),
    ],
    "Mymensingh": [
        ("Ganginar Par", "গাঙ্গিনার পাড়"), ("Charpara", "চরপাড়া"), ("Town Hall", "টাউন হল"),
        ("Kachijhuli", "কাচিঝুলি"), ("Akua", "আকুয়া"),
    ],
    "Cumilla": [
        ("Kandirpar", "কান্দিরপাড়"), ("Tomsom Bridge", "টমছম ব্রিজ"), ("Laksam", "লাকসাম"),
        ("Chauddagram", "চৌদ্দগ্রাম"), ("Daudkandi", "দাউদকান্দি"),
    ],
    "Bogura": [("Satmatha", "সাতমাথা"), ("Sherpur", "শেরপুর"), ("Shibganj", "শিবগঞ্জ")],
    "Jashore": [("Chowrasta", "চৌরাস্তা"), ("Monirampur", "মনিরামপুর"), ("Benapole", "বেনাপোল")],
    "Cox's Bazar": [("Kolatoli", "কলাতলী"), ("Laboni Beach", "লাবণী বিচ"), ("Teknaf", "টেকনাফ"),
                    ("Ukhia", "উখিয়া")],
}
