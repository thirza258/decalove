import { createContext, useContext } from "react";
import type { Excerpt, Proposal } from "./api";
import type { FileChanges, KnowledgeDoc, KnowledgeIndex } from "./knowledge";
import type { KnowledgeRole, TruthField } from "./model";

export type SourceStatus = "connected" | "needs-permission" | "reselect" | "scanning" | "error";

export interface KnowledgeValue {
  index: KnowledgeIndex;
  version: number;
  status: Record<string, SourceStatus>;
  changes: Record<string, FileChanges>;
  canPickFolders: boolean;
  connectFolder: (write: boolean) => Promise<void>;
  addFiles: (files: File[], kind: "folder" | "files") => Promise<void>;
  rescan: (sourceId: string) => Promise<void>;
  reconnect: (sourceId: string) => Promise<void>;
  disconnect: (sourceId: string) => Promise<void>;
  setEnabled: (sourceId: string, enabled: boolean) => void;
  setRole: (sourceId: string, path: string, role: KnowledgeRole) => void;
  setTruth: (sourceId: string, path: string, truth: TruthField[]) => void;
  docs: (sourceId: string) => KnowledgeDoc[];
  importDocument: (sourceId: string, path: string) => Promise<Proposal>;
  markSynced: (paths: string[]) => void;
  excerpts: (instruction: string) => Excerpt[];
  writeDocs: (files: Record<string, string>) => Promise<string>;
  error: string;
}

export const KnowledgeContext = createContext<KnowledgeValue | null>(null);

export function useKnowledge(): KnowledgeValue {
  const value = useContext(KnowledgeContext);
  if (!value) throw new Error("Knowledge views need the knowledge provider");
  return value;
}
