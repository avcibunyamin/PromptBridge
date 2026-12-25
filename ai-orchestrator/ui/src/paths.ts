/** The last folder of a macOS/Linux (`/a/b`) or Windows (`C:\a\b`) path; the path itself when there is none. */
export const folderName = (path: string) => path.split(/[\\/]/).filter(Boolean).pop() || path
