import { InferSchema, type PromptMetadata } from "xmcp";
import { readCommandFile } from "../utils/command-reader";

export const schema = {};

export const metadata: PromptMetadata = {
  name: "deep_research",
  title: "Deep Research Mode",
  description:
    "Comprehensive research mode for investigating topics, gathering information, and analyzing findings.",
  role: "user",
};

export default function promptHandler({}: InferSchema<typeof schema>) {
  return readCommandFile("deep-research.md");
};
