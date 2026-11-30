/**
 * Small shared controls: dialogs, pickers and the editors for conditions and effects.
 * Every picker shows names, never ids, and says when a reference is broken.
 */

import { useEffect, useId, useRef } from "react";
import type { ReactNode } from "react";
import { makeCondition, makeEffect, characterLabel, expressionsOf, isAudio, sceneLabel } from "./model";
import type { Asset, Condition, ContentType, Effect, Project, Scalar, Variable } from "./model";
import { useAssetUrl } from "./util";

export function Modal({ title, onClose, children, actions, wide = false, label }: {
  title: string; onClose: () => void; children: ReactNode; actions?: ReactNode; wide?: boolean; label?: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const heading = useId();
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    const first = box.current?.querySelector<HTMLElement>("input, textarea, select, button:not(.ed-modal-close)");
    first?.focus();
    return () => previous?.focus?.();
  }, []);
  return (
    <div className="ed-modal-backdrop" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className={`ed-modal${wide ? " wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby={heading}
        aria-label={label} onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } }}>
        <header><h2 id={heading}>{title}</h2><button className="ed-modal-close" aria-label="Close" onClick={onClose}>✕</button></header>
        <div className="ed-modal-body">{children}</div>
        {actions && <footer>{actions}</footer>}
      </div>
    </div>
  );
}

export function Field({ label, children, hint, inline = false }: { label: string; children: ReactNode; hint?: string; inline?: boolean }) {
  return (
    <label className={`ed-field${inline ? " inline" : ""}`}>
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function SceneSelect({ project, value, onChange, none = "Continue in this scene", label }: {
  project: Project; value: string | null; onChange: (id: string | null) => void; none?: string; label?: string;
}) {
  const missing = value !== null && !project.scenes.some((s) => s.id === value);
  return (
    <select aria-label={label} value={value ?? ""} className={missing ? "ed-broken" : undefined}
      onChange={(e) => onChange(e.target.value || null)}>
      <option value="">{none}</option>
      {missing && <option value={value!}>⚠ {value} (deleted)</option>}
      {project.scenes.map((s) => <option key={s.id} value={s.id}>{sceneLabel(s)}{s.chapter ? ` · ${s.chapter}` : ""}</option>)}
    </select>
  );
}

export function CharacterSelect({ project, value, onChange, none, label }: {
  project: Project; value: string | null; onChange: (id: string | null) => void; none?: string; label?: string;
}) {
  const missing = value !== null && !project.characters.some((c) => c.id === value);
  return (
    <select aria-label={label} value={value ?? ""} className={missing ? "ed-broken" : undefined}
      onChange={(e) => onChange(e.target.value || null)}>
      {none !== undefined ? <option value="">{none}</option> : !value && <option value="">Choose…</option>}
      {missing && <option value={value!}>⚠ {value} (deleted)</option>}
      {project.characters.map((c) => <option key={c.id} value={c.id}>{characterLabel(c)}</option>)}
    </select>
  );
}

export function ExpressionSelect({ project, characterId, value, onChange, label }: {
  project: Project; characterId: string | null; value: string; onChange: (value: string) => void; label?: string;
}) {
  const character = project.characters.find((c) => c.id === characterId);
  const names = expressionsOf(character);
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} disabled={!character}>
      <option value="">{character ? `Default (${character.defaultExpression || "neutral"})` : "—"}</option>
      {value && !names.includes(value) && <option value={value}>⚠ {value} (not defined)</option>}
      {names.map((name) => <option key={name} value={name}>{name}</option>)}
    </select>
  );
}

export function AssetSelect({ project, value, kinds, onChange, label, none = "None" }: {
  project: Project; value: string | null; kinds: ContentType[]; onChange: (id: string | null) => void; label?: string; none?: string;
}) {
  const options = project.assets.filter((a) => kinds.includes(a.contentType));
  const missing = value !== null && !project.assets.some((a) => a.id === value);
  return (
    <select aria-label={label} value={value ?? ""} className={missing ? "ed-broken" : undefined} onChange={(e) => onChange(e.target.value || null)}>
      <option value="">{none}</option>
      {missing && <option value={value!}>⚠ missing asset</option>}
      {options.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
    </select>
  );
}

export function AssetThumb({ asset, size = 56 }: { asset: Asset; size?: number }) {
  const url = useAssetUrl();
  if (isAudio(asset)) return <span className="ed-thumb audio" style={{ width: size, height: size }} aria-hidden="true">♪</span>;
  return <img className="ed-thumb" src={url(asset.id)} alt="" width={size} height={size} loading="lazy" draggable={false} />;
}

export function ValueInput({ variable, value, onChange, label }: {
  variable: Variable | undefined; value: Scalar | null; onChange: (value: Scalar) => void; label?: string;
}) {
  if (variable?.type === "boolean") {
    return <select aria-label={label} value={String(value === true)} onChange={(e) => onChange(e.target.value === "true")}>
      <option value="true">true</option><option value="false">false</option></select>;
  }
  if (variable?.type === "enum") {
    return <select aria-label={label} value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}>
      {variable.options.map((o) => <option key={o} value={o}>{o}</option>)}</select>;
  }
  if (variable?.type === "integer" || variable?.type === "float") {
    return <input aria-label={label} type="number" step={variable.type === "integer" ? 1 : "any"} value={typeof value === "number" ? value : 0}
      onChange={(e) => { const n = Number(e.target.value); onChange(variable.type === "integer" ? Math.round(n) : n); }} />;
  }
  return <input aria-label={label} value={value === null ? "" : String(value)} maxLength={200} onChange={(e) => onChange(e.target.value)} />;
}

export function ConditionsEditor({ project, conditions, onChange, empty = "Always" }: {
  project: Project; conditions: Condition[]; onChange: (conditions: Condition[]) => void; empty?: string;
}) {
  if (!project.variables.length) return <p className="ed-muted">Create a variable to add requirements.</p>;
  return (
    <div className="ed-rules">
      {!conditions.length && <p className="ed-muted">{empty}</p>}
      {conditions.map((condition, index) => {
        const variable = project.variables.find((v) => v.id === condition.variableId);
        const set = (patch: Partial<Condition>) => onChange(conditions.map((c, i) => (i === index ? { ...c, ...patch } : c)));
        return (
          <div className="ed-rule" key={index}>
            {index > 0 && <span className="ed-and">and</span>}
            <select aria-label="Variable" value={condition.variableId} onChange={(e) => set(makeCondition(project, e.target.value))}>
              {!variable && <option value={condition.variableId}>⚠ {condition.variableId}</option>}
              {project.variables.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
            <select aria-label="Comparison" value={condition.op} onChange={(e) => set({ op: e.target.value as Condition["op"] })}>
              {["==", "!=", ">", ">=", "<", "<="].map((op) => <option key={op} value={op}>{op}</option>)}
            </select>
            <ValueInput label="Value" variable={variable} value={condition.value} onChange={(value) => set({ value })} />
            <button className="ed-icon" aria-label="Remove requirement" onClick={() => onChange(conditions.filter((_, i) => i !== index))}>✕</button>
          </div>
        );
      })}
      {conditions.length < 10 && <button className="ed-link" onClick={() => onChange([...conditions, makeCondition(project, project.variables[0].id)])}>+ Requirement</button>}
    </div>
  );
}

export function EffectsEditor({ project, effects, onChange }: { project: Project; effects: Effect[]; onChange: (effects: Effect[]) => void }) {
  if (!project.variables.length) return <p className="ed-muted">Create a variable to add consequences.</p>;
  return (
    <div className="ed-rules">
      {effects.map((effect, index) => {
        const variable = project.variables.find((v) => v.id === effect.variableId);
        const set = (patch: Partial<Effect>) => onChange(effects.map((c, i) => (i === index ? { ...c, ...patch } : c)));
        return (
          <div className="ed-rule" key={index}>
            <select aria-label="Variable" value={effect.variableId} onChange={(e) => set(makeEffect(project, e.target.value))}>
              {!variable && <option value={effect.variableId}>⚠ {effect.variableId}</option>}
              {project.variables.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
            </select>
            <select aria-label="Change" value={effect.op} onChange={(e) => set({ op: e.target.value as Effect["op"] })}>
              <option value="set">=</option><option value="add">+=</option><option value="subtract">−=</option><option value="toggle">toggle</option>
            </select>
            {effect.op !== "toggle" && <ValueInput label="Value" variable={variable} value={effect.value} onChange={(value) => set({ value })} />}
            <button className="ed-icon" aria-label="Remove consequence" onClick={() => onChange(effects.filter((_, i) => i !== index))}>✕</button>
          </div>
        );
      })}
      {effects.length < 10 && <button className="ed-link" onClick={() => onChange([...effects, makeEffect(project, project.variables[0].id)])}>+ Consequence</button>}
    </div>
  );
}
