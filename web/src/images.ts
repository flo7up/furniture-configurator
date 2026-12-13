// Reference images for the chat: photos or sketches of furniture the person likes.
//
// Every image is scaled down here before it is sent, so a message stays small whatever the phone camera
// made: the designer gets at most 1600 px on the long edge (plenty for proportions, details and sizes
// written on a sketch), the chat and the quality page a 480 px preview. Both are JPEG on white, so
// transparent PNG sketches stay readable.

export const MAX_IMAGES = 4; // per message; the server checks the same limit
const MAX_EDGE = 1600;
const PREVIEW_EDGE = 480;
const MAX_FILE_BYTES = 40_000_000; // larger files are refused before decoding

export interface ChatImage {
  id: string;
  /** Base64 JPEG for the designer, without the data: prefix. */
  data: string;
  /** Base64 JPEG preview, without the data: prefix. */
  thumb: string;
  width: number;
  height: number;
}

export class ImageReadError extends Error {}

type Source = ImageBitmap | HTMLImageElement;

async function decode(file: Blob): Promise<Source> {
  if (typeof createImageBitmap === "function") {
    try {
      return await createImageBitmap(file, { imageOrientation: "from-image" });
    } catch {
      /* some browsers refuse the options or the format: try an <img> */
    }
  }
  const url = URL.createObjectURL(file);
  try {
    const img = new Image();
    img.decoding = "async";
    img.src = url;
    await img.decode();
    return img;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function sizeOf(src: Source): [number, number] {
  return "naturalWidth" in src ? [src.naturalWidth, src.naturalHeight] : [src.width, src.height];
}

function encode(src: Source, width: number, height: number, edge: number, quality: number): [string, number, number] {
  const scale = Math.min(1, edge / Math.max(width, height));
  const w = Math.max(1, Math.round(width * scale));
  const h = Math.max(1, Math.round(height * scale));
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new ImageReadError("This browser cannot prepare images.");
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, w, h);
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(src, 0, 0, w, h);
  return [canvas.toDataURL("image/jpeg", quality).split(",")[1] ?? "", w, h];
}

/** A photo or sketch, scaled down and ready to send. */
export async function prepareImage(file: Blob): Promise<ChatImage> {
  if (file.type && !file.type.startsWith("image/")) throw new ImageReadError("Only images can be attached.");
  if (file.size > MAX_FILE_BYTES) throw new ImageReadError("That image file is too large.");
  let src: Source;
  try {
    src = await decode(file);
  } catch {
    throw new ImageReadError("This image could not be read. Try a JPEG or PNG photo.");
  }
  const [width, height] = sizeOf(src);
  if (!width || !height) throw new ImageReadError("This image could not be read. Try a JPEG or PNG photo.");
  const [data, w, h] = encode(src, width, height, MAX_EDGE, 0.85);
  const [thumb] = encode(src, width, height, PREVIEW_EDGE, 0.72);
  if ("close" in src) src.close();
  if (!data || !thumb) throw new ImageReadError("This image could not be read. Try a JPEG or PNG photo.");
  return { id: Math.random().toString(36).slice(2, 10), data, thumb, width: w, height: h };
}

/** The image files among dropped or pasted items. */
export function imageFiles(list: FileList | DataTransferItemList | null | undefined): File[] {
  if (!list) return [];
  const out: File[] = [];
  for (const item of Array.from(list as ArrayLike<File | DataTransferItem>)) {
    const file = item instanceof File ? item : item.kind === "file" ? item.getAsFile() : null;
    if (file && (file.type.startsWith("image/") || /\.(jpe?g|png|webp|gif|heic|heif|avif|bmp)$/i.test(file.name))) out.push(file);
  }
  return out;
}

export const jpegUrl = (base64: string) => `data:image/jpeg;base64,${base64}`;
