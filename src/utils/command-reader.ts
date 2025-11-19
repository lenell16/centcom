import path from "node:path";

export const readFile = async (filePath: string): Promise<string> => {
  const fs = await import("node:fs/promises");

  try {
    return await fs.readFile(filePath, "utf8");
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") {
      throw new Error(`Command file not found: ${filePath}`);
    }

    throw new Error(`Error reading ${filePath.split("/").pop() ?? filePath}: ${String(error)}`);
  }
};

export const getCommandsDir = () => {
  const commandsPath = "/Users/alonzothomas/Developer/personal/centcom-ts/src/commands";
  // console.log("🔍 Resolving commands directory path:", commandsPath);
  return commandsPath;
};

export const resolvePath = (segment: string) => path.join(getCommandsDir(), segment);

export const readCommandFile = async (filename: string): Promise<string> => {
  const filePath = resolvePath(filename);
  // console.log('📁 Attempting to read command file:', filePath);
  return readFile(filePath);
};
