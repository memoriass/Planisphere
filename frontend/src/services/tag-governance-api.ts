export type AdminTagCategory = {id: number; name: string; color: string; order: number; default: boolean; version: number};

export type AdminTag = {
  id: number; version: number; categoryId: number; categoryName: string; description: string;
  names: string[]; suggestionIds: number[]; implicationIds: number[]; postCount: number; published: boolean;
};

export type TagRelationEdge = {
  fromId: number; toId: number; resultFromId: number | null; resultToId: number | null;
  fromName: string; toName: string; resultFromName: string | null; resultToName: string | null;
  action: "rewrite" | "deduplicate" | "removeSelfEdge";
};

export type TagMergePreview = {
  previewId: string; expiresAt: string; source: AdminTag; target: AdminTag;
  sourcePostCount: number; duplicatePostCount: number; styleIds: number[]; duplicateStyleCount: number;
  publishedResult: boolean; redirectedIdCount: number;
  relationEdges: {suggestions: TagRelationEdge[]; implications: TagRelationEdge[]};
  relationCounts: {suggestions: number; implications: number};
};
