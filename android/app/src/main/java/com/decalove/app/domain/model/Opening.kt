package com.decalove.app.domain.model

/**
 * The authored opening, kept deliberately identical to
 * `frontend/src/game/opening.ts` and `game/decalove/60_static_opening.rpy`.
 *
 * It exists so New Game plays instantly, before the engine's first batch is read. The
 * server holds the same steps at indices 0-19. The choice is server index 14 and handoff
 * ends at index 19; both clients fast-forward with `POST /skip` at those points.
 *
 * This is presentation data, not a second story engine. Nothing here changes state.
 */
object Opening {
    const val CHOICE_STEP: Int = 14
    const val LAST_STEP: Int = 19
    const val BATCH_ID: String = "opening"

    val beforeChoice: List<StoryStep> = listOf(
        narration(0, "classroom", "You have transferred into Class 2-B six weeks into the school year. The seats are arranged, the cliques are set, and everyone has already decided who they are."),
        narration(1, "classroom", "Class 2-B smells of chalk dust and floor wax. Everyone stops to look as you walk in.", "aiko", "composed"),
        speak(2, "classroom", "aiko", "composed", "You must be the transfer. I'm Aiko — class representative. If you need your syllabus or a locker assignment, let me know after homeroom."),
        speak(3, "classroom", "ren", "amused", "Six weeks in. Bold. I respect it. If you need someone to show you which teachers actually check the homework, I'm by the art room."),
        narration(4, "classroom", "Beside the clock, a festival notice reads: 'A Place for Us. One postcard. One place that matters.' The lunch chime cuts through the room.", "aiko", "composed"),

        narration(5, "cafeteria", "The hallways are a chaotic rush, pushing you toward the long tables of the cafeteria."),
        narration(6, "cafeteria", "Before you can even find a seat, a blur of motion slides into the space next to you.", "mika", "excited"),
        speak(7, "cafeteria", "mika", "excited", "HEY! You're the new one, right? I'm Mika. You're sitting with us — no arguments, I already saved the bench."),
        speak(8, "cafeteria", "ren", "amused", "Give them room to breathe, Mika. Not everyone runs on rocket fuel."),
        narration(9, "cafeteria", "The noise of the cafeteria washes over the table. It's loud, but strangely comforting."),

        narration(10, "library", "Escaping the noise, you find the library. The smell of old paper is a welcome relief."),
        narration(11, "library", "Tall shelves cast long shadows. You spot someone shelving books in the quiet corner.", "haruto", "composed"),
        speak(12, "library", "haruto", "composed", "...You're in my light."),
        narration(13, "library", "Beside the returns tray lies a blue notebook marked 'A Place for Us'. Four different pens have annotated the plan. The volunteer page is still blank."),
        StoryStep(
            stepId = stepId(14),
            index = 14,
            batchId = BATCH_ID,
            type = StepType.CHOICE,
            location = "library",
            characters = emptyList(),
            narration = "The afternoon opens up. What do you do with it?",
            dialogue = null,
            nextChoices = listOf(
                Choice("aiko", "Go find Aiko — she mentioned something about council work."),
                Choice("ren", "See if Ren is still in the art room."),
                Choice("mika", "Take Mika up on that offer to show you around."),
                Choice("haruto", "Stay here with Haruto and the quiet."),
                Choice("rooftop", "Go explore the rooftop everyone keeps mentioning."),
            ),
            relationshipChanges = emptyMap(),
            emotion = emptyMap(),
            visual = VisualSpec("library", null, null, null, null, null, null, null),
            backgroundAsset = null,
            characterAsset = null,
            fallback = false,
        ),
    )

    val afterChoice: List<StoryStep> = listOf(
        narration(15, "library", "The library clock clicks into the space between conversations."),
        narration(16, "library", "A loose page lifts in the draft from the corridor, then settles."),
        narration(17, "library", "Somewhere beyond the shelves, a book slides into its place."),
        narration(18, "library", "The blue notebook rests beside the returns tray, open to the unfinished plan."),
        narration(19, "library", "For a moment, the school is a collection of small sounds, each from a different direction."),
    )

    private fun stepId(index: Int): String = "opening_${index.toString().padStart(5, '0')}"

    private fun narration(
        index: Int,
        location: String,
        text: String,
        character: String? = null,
        expression: String? = null,
    ): StoryStep = StoryStep(
        stepId = stepId(index),
        index = index,
        batchId = BATCH_ID,
        type = StepType.NARRATION,
        location = location,
        characters = listOfNotNull(character),
        narration = text,
        dialogue = null,
        nextChoices = emptyList(),
        relationshipChanges = emptyMap(),
        emotion = emptyMap(),
        visual = VisualSpec(location, character, expression, null, null, null, null, null),
        backgroundAsset = null,
        characterAsset = null,
        fallback = false,
    )

    private fun speak(
        index: Int,
        location: String,
        speaker: String,
        expression: String,
        text: String,
    ): StoryStep = StoryStep(
        stepId = stepId(index),
        index = index,
        batchId = BATCH_ID,
        type = StepType.DIALOGUE,
        location = location,
        characters = listOf(speaker),
        narration = null,
        dialogue = DialogueLine(speaker, text, expression),
        nextChoices = emptyList(),
        relationshipChanges = emptyMap(),
        emotion = emptyMap(),
        visual = VisualSpec(location, speaker, expression, null, null, null, null, null),
        backgroundAsset = null,
        characterAsset = null,
        fallback = false,
    )
}