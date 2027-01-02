import type { Mode } from "./api";
import { humanize, sentence } from "./text";

export const MODE_INFO: Record<Mode, { label: string; help: string }> = {
  auto: { label: "Auto", help: "Picks a method from the wording of the question." },
  local: { label: "Local", help: "For facts about a named person, organization or thing." },
  global: { label: "Global", help: "For themes across all documents. Uses groups of related entities." },
  multi_hop: { label: "Multi-hop", help: "For questions that connect several facts. Follows relationships step by step." },
  hybrid: { label: "Hybrid baseline", help: "Keyword and meaning search combined, without the graph. Useful for comparison." },
  vector: { label: "Vector", help: "Finds passages with a similar meaning. No graph." },
  keyword: { label: "Keyword", help: "Finds passages that share words with the question. No graph." },
};
export const modeLabel = (m: string) => MODE_INFO[m as Mode]?.label ?? sentence(humanize(m));
