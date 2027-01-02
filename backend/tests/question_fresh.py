"""Everyday documents and questions as people type them: misspelled, short, chatty, or in other words than the source.

(question, accepted answers separated by "|"); None: the documents speak of the topic but do not say it, so the app has to decline."""

DOCS = {
    "bread.md": """# Sourdough at home

Feed the starter with equal parts of flour and water twelve hours before you mix the dough. It is ready when a spoonful floats.

## Dough

Mix 500 g of strong flour with 350 g of water and leave it for half an hour. Add 100 g of starter and 10 g of salt. Fold the dough every thirty minutes, four times in all.

## Baking

Heat the oven to 240 degrees with the pot inside. Bake with the lid on for 25 minutes, then take the lid off for another 20. Let the loaf cool for two hours before you cut it, because the crumb is still setting.

Keep the bread in a paper bag. It stays fresh for four days and can be frozen in slices.
""",
    "bicycle.txt": """Workshop notes for the hire bicycles

Tyres should be pumped to 4 bar at the front and 4.5 bar at the rear. Check the pressure every Monday.

If the brakes squeal, clean the rim with alcohol and rub the pads with sandpaper. Worn pads must be replaced as soon as the grooves have disappeared.

The chain is oiled every 300 kilometres. Wipe off what is left after ten minutes, otherwise it collects sand.

Flat battery: the light dynamo charges it after about an hour of riding. Bicycles with a bent frame are not repaired but sent back to the maker.
""",
    "travel.md": """# Travel rules for staff

Book trains through the travel desk at least seven days ahead. Flights are allowed only when the journey by rail takes longer than six hours.

Hotel rooms may cost up to 130 euros a night, breakfast included. Anything above that needs the signature of your head of department.

**How do I get my money back?** Hand in the receipts within thirty days. The accounts office pays on the 15th of the following month.

**What if I lose a receipt?** Write a short statement and have it countersigned. Claims over 50 euros are not paid without a receipt.

Private cars are reimbursed at 30 cents a kilometre. Parking fines are never refunded.
""",
    "tomato.txt": """Tomatoes on the balcony

Sow the seeds indoors in late February and put the plants outside after the last frost, usually in the middle of May. Each plant wants a pot of at least 15 litres and six hours of sun.

Water them in the morning, at the root and never on the leaves, as wet leaves bring blight. In hot weeks a plant drinks two litres a day.

Pinch out the side shoots every week. Pick the fruit when it comes away with a light twist. Green ones ripen on a windowsill beside an apple.
""",
    "school.html": """<html><head><title>Ridge Lane Primary: information for parents</title></head><body><h1>Ridge Lane Primary</h1>
<p>Lessons begin at 8:40 and end at 15:10. The gate is locked at 8:50, and late children report to the office.</p>
<p>Lunch costs 3.20 a day and is ordered by Thursday for the week after. Children with allergies bring a letter from a doctor.</p>
<p>The swimming lessons for year 4 are on Wednesdays from October to March. Mrs Oduya teaches them, and the bus is free.</p>
<p>To report an absence, call 555 0142 before nine o'clock.</p></body></html>""",
}

QUESTIONS = [
    ("How long should the bread cool?", "two hours"),
    ("what temprature for the oven", "240"),
    ("how much salt", "10 g"),
    ("ok so lets say i want to bake, how hot does the oven need to be??", "240"),
    ("when is the starter ready", "floats"),
    ("how to store the loaf", "paper bag"),
    ("can u tell me how offen to fold the doe", "thirty minutes|four times"),
    ("how long does the bread last", "four days"),
    ("what flour brand is best", None),
    ("tire pressure front", "4 bar"),
    ("tyre presure rear wheel", "4.5"),
    ("my brakes are making noise what should i do", "alcohol|sandpaper"),
    ("how often to lubricate the chain", "300"),
    ("When do brake pads have to be swapped?", "grooves"),
    ("how much does a new chain cost", None),
    ("what happens to bikes with a bent fraim", "maker"),
    ("how far ahead do i need to book a train", "seven days"),
    ("max hotel price", "130"),
    ("when can i fly insted of taking the train", "six hours"),
    ("how do i get reimbursed", "receipts|30 cents"),
    ("lost my reciept what now", "statement"),
    ("When does accounts pay out?", "15th"),
    ("mileage rate for my own car", "30 cents"),
    ("do i get money back for a parking ticket", "never"),
    ("How much is the daily allowance for food?", None),
    ("when to sow tomatos", "February"),
    ("best time to put tomato plants outside", "May|frost"),
    ("how much water does a tomato plant need", "two litres"),
    ("wen shud i water the tomatoes", "morning"),
    ("when are tomatoes ready to harvest", "twist"),
    ("size of pot for tomatoes", "15 litres"),
    ("when to harvest cucumbers", None),
    ("which fertiliser for tomatoes", None),
    ("what time does school start", "8:40"),
    ("when does skool finish", "15:10"),
    ("price of lunch", "3.20"),
    ("who is the swimming teacher", "Oduya"),
    ("my kid is ill who do i phone", "555 0142"),
    ("what day is swiming", "Wednesday"),
    ("when are the summer holidays", None),
    ("who is the head teacher", None),
    ("how do i make pizza", None),
]
