/** Built-in scene templates (PRD §21): common sequences, made from the project's own cast. */

import { makeEvent } from "./model";
import type { Project, StoryEvent } from "./model";

export interface SceneTemplate { id: string; name: string; description: string; build: (project: Project) => StoryEvent[] }

const who = (project: Project, index: number) => project.characters[index]?.id ?? null;

export const SCENE_TEMPLATES: SceneTemplate[] = [
  { id: "introduction", name: "Character introduction", description: "Fade in, a first expression, a first line.", build: (p) => [
    makeEvent("background", p, { assetHint: "where we meet them" }),
    makeEvent("show", p, { characterId: who(p, 0), x: 0.5, transition: "fade" }),
    makeEvent("dialogue", p, { speakerId: null, text: "Someone is already there, as if they had been waiting." }),
    makeEvent("dialogue", p, { speakerId: who(p, 0), text: "Oh. You must be new." }),
  ] },
  { id: "conversation", name: "Conversation", description: "Two people on stage, four alternating lines.", build: (p) => [
    makeEvent("show", p, { characterId: who(p, 0), x: 0.28 }),
    makeEvent("show", p, { characterId: who(p, 1) ?? who(p, 0), x: 0.72 }),
    ...["So. Here we are.", "Here we are.", "Are you going to say it, or am I?", "…You first."].map((text, i) =>
      makeEvent("dialogue", p, { speakerId: who(p, i % 2) ?? who(p, 0), text })),
  ] },
  { id: "flashback", name: "Flashback", description: "Sepia, a softer focus, and back to the present.", build: (p) => [
    makeEvent("background", p, { assetHint: "the past", tint: "#b08a5a", blur: 2, transition: "dissolve", duration: 1.2 }),
    makeEvent("dialogue", p, { text: "It was the summer before everything changed." }),
    makeEvent("wait", p, { seconds: 1 }),
    makeEvent("background", p, { assetHint: "the present", transition: "dissolve", duration: 1.2 }),
  ] },
  { id: "dream", name: "Dream sequence", description: "A violet haze and music that does not belong anywhere.", build: (p) => [
    makeEvent("music", p, { assetHint: "dream", action: "play" }),
    makeEvent("background", p, { assetHint: "a place that cannot exist", tint: "#8a7ac2", blur: 4, transition: "fade", duration: 2 }),
    makeEvent("dialogue", p, { text: "The corridor goes on longer than the building does." }),
  ] },
  { id: "battle", name: "Battle dialogue", description: "Impact, a challenge and an answer.", build: (p) => [
    makeEvent("sound", p, { assetHint: "impact" }),
    makeEvent("show", p, { characterId: who(p, 0), x: 0.28, expression: "" }),
    makeEvent("show", p, { characterId: who(p, 1) ?? who(p, 0), x: 0.72, flip: true }),
    makeEvent("dialogue", p, { speakerId: who(p, 1) ?? who(p, 0), text: "That's the best you've got?" }),
    makeEvent("dialogue", p, { speakerId: who(p, 0), text: "That was the warning." }),
  ] },
  { id: "shop", name: "Shop", description: "Buy something or leave; buying needs enough of a variable.", build: (p) => {
    const money = p.variables.find((v) => v.type === "integer" || v.type === "float");
    return [
      makeEvent("dialogue", p, { speakerId: who(p, 0), text: "Take your time. Everything's for sale except the cat." }),
      makeEvent("choice", p, { prompt: "What will you buy?", options: [
        { id: "o_buy", text: "The map (10)", target: null, note: "",
          conditions: money ? [{ variableId: money.id, op: ">=", value: 10 }] : [],
          effects: money ? [{ variableId: money.id, op: "subtract", value: 10 }] : [] },
        { id: "o_leave", text: "Nothing today", target: null, conditions: [], effects: [], note: "" },
      ] }),
    ];
  } },
  { id: "ending", name: "Ending", description: "The music fades and the story closes.", build: (p) => [
    makeEvent("music", p, { action: "stop", fade: 3 }),
    makeEvent("background", p, { assetHint: "the last place", transition: "fade", duration: 2 }),
    makeEvent("dialogue", p, { text: "And that was where the story stopped, for now." }),
    makeEvent("ending", p, { title: "The End", kind: "normal" }),
  ] },
  { id: "credits", name: "Credits", description: "A quiet roll of names before the end.", build: (p) => [
    makeEvent("background", p, { assetHint: "credits", transition: "fade", duration: 1.5 }),
    makeEvent("dialogue", p, { text: `${p.meta.title}${p.meta.author ? ` — written by ${p.meta.author}` : ""}.`, autoAdvance: true }),
    makeEvent("dialogue", p, { text: "Thank you for playing.", autoAdvance: true }),
    makeEvent("ending", p, { title: "Credits", kind: "normal" }),
  ] },
];
