/**
 * The DecaLove Game Editor: `#/editor` lists projects, `#/editor?project=<id>` opens one,
 * and `#/game?build=<id>` plays a published web build.
 */

import { useEffect, useState } from "react";
import "./editor.css";
import { Dashboard } from "./Dashboard";
import { PublishedGame } from "./Player";
import { ProjectProvider } from "./project";
import { rootAttributes, useEditorPrefs } from "./prefs";
import { Workspace } from "./Workspace";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function params() {
  return new URLSearchParams(window.location.hash.split("?")[1] ?? "");
}

export default function EditorApp({ page }: { page: "editor" | "game" }) {
  const [query, setQuery] = useState(params);
  const [prefs] = useEditorPrefs();
  useEffect(() => {
    const follow = () => setQuery(params());
    window.addEventListener("hashchange", follow);
    return () => window.removeEventListener("hashchange", follow);
  }, []);
  if (page === "game") return <PublishedGame buildId={query.get("build") ?? ""} />;
  const projectId = query.get("project");
  const attributes = rootAttributes(prefs);
  if (!projectId || !UUID.test(projectId)) return <div className="editor-app" {...attributes}><Dashboard /></div>;
  return (
    <div className="editor-app" {...attributes}>
      <ProjectProvider id={projectId} key={projectId}>
        <Workspace initialAction={query.get("play") ? "play" : query.get("build") ? "build" : null} />
      </ProjectProvider>
    </div>
  );
}
