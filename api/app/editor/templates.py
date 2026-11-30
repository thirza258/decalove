"""Starter projects, written in DecaLove Script so they are read the way an author's are.

Each is small on purpose: enough to show a genre's moving parts (who talks, what the
player decides, what that changes) without anything to delete before writing. Pictures
and music are named but not supplied, so Project Health lists exactly what art to add.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.editor.schema import Project, ProjectMeta, Scene, Variable
from app.editor.script import import_script
from app.editor.tools import run_plan


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    genre: str
    description: str
    script: str


TEMPLATES = [
    Template("blank", "Blank project", "Any", "One empty scene. Bring your own story.", ""),
    Template("traditional", "Traditional VN", "Drama", "A meeting, a choice, and two ways the first day ends.", """
# Chapter 1
## School Gate
[bg school_gate]
[music morning]
The first day of spring term. The gate is louder than you remember.
[show Hana happy center]
Hana (happy): You made it! I was starting to think you'd skip.
“I almost did,” you admit.
Hana: Then I'm glad you didn't. Walk with me?
? What do you do?
* Walk with Hana -> Classroom
* Take the long way round -> Rooftop
## Classroom
[bg classroom]
[show Hana center]
Hana: Same seats as last year. Some things don't change.
Hana (happy): Some things do, though. You came back.
[ending good: A New Start]
## Rooftop
[bg rooftop]
[hide Hana]
The wind up here takes the words out of your mouth.
Nobody comes looking. Maybe that was the point.
[ending normal: Alone, For Now]
"""),
    Template("dating-sim", "Dating sim", "Romance", "Two people, affection that adds up, and a route each.", """
# Week One
## Café
[bg cafe]
[music light]
The café on Fifth Street smells of burnt sugar and rain.
[show Mina left]
[show Theo right]
Mina: You're the new barista? Theo said you'd be late.
Theo (embarrassed): I said you *might* be. That's different.
? Who do you answer first?
* Mina: “I'm right on time.” -> Closing Time {mina += 1}
* Theo: “Thanks for covering for me.” -> Closing Time {theo += 1}
## Closing Time
[bg cafe_night]
The chairs go up on the tables one by one.
[if mina >= 1 -> Mina's Route | Theo's Route]
## Mina's Route
[hide Theo]
[show Mina happy center]
Mina (happy): Same time tomorrow? I'll save you the good apron.
[ending good: Mina's Smile]
## Theo's Route
[hide Mina]
[show Theo happy center]
Theo (happy): You know, you could stay for coffee. After.
[ending good: Theo's Invitation]
"""),
    Template("mystery", "Mystery", "Mystery", "A locked room, a clue you can miss, and an ending that depends on it.", """
# The Locked Study
## Hallway
[bg manor_hall]
[music tension]
Rain needles the windows of Ashgrove Manor.
[show Inspector Vale center]
Inspector Vale: The study was locked from the inside. And yet.
? Where do you look first?
* The coat rack -> Coat Rack
* The study door -> Study Door
## Coat Rack
A brass key, still warm, sits in the pocket of a coat that isn't yours.
[set has_key = true]
@next Study Door
## Study Door
[bg study_door]
[if has_key == true -> Solved | Unsolved]
## Solved
Inspector Vale (surprised): A second key. Then someone walked out of a locked room.
[ending good: The Second Key]
## Unsolved
Inspector Vale: Without a way in, we're guessing. Ashgrove keeps its secret tonight.
[ending bad: The Case Goes Cold]
"""),
    Template("kinetic", "Kinetic novel", "Literary", "No choices: a story told straight through.", """
# Part One
## The Last Train
[bg station_night]
[music rain]
The last train out of Minato leaves at 11:52.
You have the ticket in one hand and the letter in the other, and neither weighs anything at all.
[show Aki center]
Aki: You don't have to read it here.
Aki: Or at all. I'd understand.
@next Morning
## Morning
[bg seaside_morning]
[music stop]
By morning the sea is the colour of the envelope.
You open it.
[ending normal: The Letter]
"""),
    Template("adventure", "Choice-based adventure", "Adventure", "A fork in the road with three endings.", """
# The Old Road
## Crossroads
[bg crossroads]
[music adventure]
Three roads leave the village. The map only shows two of them.
[show Rook center]
Rook: Pick fast. The light's going.
? Which road?
* The forest road -> Forest
* The mountain pass -> Pass {courage += 1}
* The road that isn't on the map -> Hidden Road [if courage >= 0] {courage += 2}
## Forest
[bg forest]
Rook: Quiet in here. Too quiet, my nan would say.
[ending normal: Safe Passage]
## Pass
[bg mountain_pass]
Rook (surprised): You actually climbed it. Huh.
[ending good: Above the Clouds]
## Hidden Road
[bg hidden_road]
The road ends at a door standing in the middle of the field.
[if courage >= 2 -> Door | Forest]
## Door
Rook: Well. Knock, then.
[ending secret: The Door in the Field]
"""),
    Template("horror", "Horror", "Horror", "Slow dread and a choice that can go wrong.", """
# Night Shift
## Lobby
[bg hospital_lobby]
[music low_hum]
The lights on the third floor keep coming on by themselves.
[show Nurse Ito center]
Nurse Ito: Don't take the stairs after midnight. Just… don't.
? It's 12:04.
* Take the stairs -> Stairs {fear += 2}
* Wait for the lift -> Lift
## Stairs
[bg stairwell]
[sound footsteps]
Your footsteps. Then, a beat late, someone else's.
[ending bad: Third Floor]
## Lift
[bg lift]
The doors close. The lift goes down, though you pressed up.
[ending normal: Basement]
"""),
    Template("comedy", "Comedy", "Comedy", "A disaster in three lines and a punchline.", """
## Kitchen
[bg kitchen]
[music silly]
[show Gran left]
[show Pip right]
Gran: Who put the cat in charge of the cake?
Pip (embarrassed): In my defence, he volunteered.
? What now?
* Blame the cat -> Verdict {chaos += 1}
* Eat the evidence -> Verdict {chaos += 2}
## Verdict
[if chaos >= 2 -> Crumbs | Cat]
## Crumbs
Gran: You have icing on your eyebrows.
[ending good: Delicious Crime]
## Cat
The cat, sensing injustice, leaves for good. He is back in four minutes.
[ending normal: Feline Justice]
"""),
    Template("school-life", "School life", "Slice of life", "A club, a deadline and a friend who needs a hand.", """
# Club Week
## Club Room
[bg club_room]
[music afternoon]
[show Yui center]
Yui: Three days to the festival and the banner says WELCOME TO THE FESTIBAL.
? How do you help?
* Repaint it together -> After School {friendship += 1}
* Say it's charming as it is -> After School
## After School
[bg school_corridor]
[if friendship >= 1 -> Paint | Charm]
## Paint
Yui (happy): It's straight! It's spelled right! I could cry.
[ending good: Festival Ready]
## Charm
Yui: People are taking photos of it. Is that… good?
[ending normal: Famous Typo]
"""),
    Template("rpg-dialogue", "RPG dialogue", "Fantasy", "A shopkeeper conversation with gold, reputation and a quest hook.", """
## Shop
[bg shop]
[music town]
[show Merchant Oda center]
Merchant Oda: Potions, maps, rumours. Two of those cost money.
? Ask about…
* The rumours -> Rumour {reputation += 1}
* The map (10 gold) -> Map [if gold >= 10] {gold -= 10}
* Nothing. Leave -> Leave
## Rumour
Merchant Oda: Something lives under the old bridge. It pays well to find out what.
@next Leave
## Map
Merchant Oda (happy): A fine choice. Mind the bridge.
@next Leave
## Leave
[ending normal: Back on the Road]
"""),
]
TEMPLATE_IDS = {template.id for template in TEMPLATES}


def catalogue() -> list[dict]:
    return [{"id": t.id, "name": t.name, "genre": t.genre, "description": t.description} for t in TEMPLATES]


def build_project(template_id: str, *, title: str = "", author: str = "") -> Project:
    template = next((t for t in TEMPLATES if t.id == template_id), None)
    if template is None:
        raise ValueError(f"Unknown template {template_id!r}.")
    fallback = template.name if template.id != "blank" else "Untitled visual novel"
    project = Project(meta=ProjectMeta(title=title.strip()[:120] or fallback, author=author.strip()[:120],
                                       description=template.description, template=template.id))
    if not template.script:
        project.scenes.append(Scene(id="scene_1", name="Scene 1"))
        project.settings.startSceneId = "scene_1"
        return project
    if template.id == "rpg-dialogue":  # starting gold, so the shop's requirement means something
        project.variables.append(Variable(id="gold", name="gold", type="integer", initial=25))
    reading = import_script(project, template.script)
    return run_plan(project, reading.ops).project
