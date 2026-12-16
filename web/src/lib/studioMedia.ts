import { PUBLIC_SITE } from "@/lib/api";

export type CardDesign = {
  kind: "封面" | "要点" | "引用";
  theme: "蓝调" | "松绿" | "朱砂";
  shape: "2.35:1" | "16:9" | "1:1" | "3:4";
  text: string;
  credit: string;
};

export type ImagePlacement = {
  id: string;
  name: string;
  // One-based Markdown block or X post. Zero is the start of an article, -1 is a separate cover.
  after: number;
  width: 50 | 75 | 100;
  caption: string;
  card?: CardDesign;
};

export type StudioImage = ImagePlacement & { src: string };
export const MAX_IMAGES = 12;
export const mediaKey = (id: string) => `aihot.media.${PUBLIC_SITE ? "public" : "admin"}.${id}`;

// Only the placement list goes in draft history / recovery. Never hydrate arbitrary
// URLs from stored post JSON into an image or the clipboard.
export function placements(images: StudioImage[]): ImagePlacement[] {
  return images.map(({ src: _src, ...placement }) => placement);
}

export function restoreImages(list: ImagePlacement[] = []): StudioImage[] {
  if (!Array.isArray(list)) return [];
  return list.filter(item => item && typeof item.id === "string" && Number.isInteger(item.after))
    .slice(0, MAX_IMAGES).map(item => ({
      id: item.id, name: String(item.name || "配图"), caption: String(item.caption || ""),
      width: item.width === 50 || item.width === 75 ? item.width : 100,
      after: Math.max(-1, item.after), card: item.card, src: "",
    }));
}

// Image bytes are immutable. A revised card gets its own id so discarding edits
// cannot change the last saved draft. Keep different posts and sites isolated.
export async function imageStore(postId: string, action: "load" | "put" | "remove", images: ImagePlacement[]) {
  const data = new Map<string, string>();
  if (!images.length) return data;
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open("aihot.studio.images", 1);
    request.onupgradeneeded = () => request.result.createObjectStore("images");
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction("images", action === "load" ? "readonly" : "readwrite");
      tx.oncomplete = () => resolve();
      tx.onabort = () => reject(tx.error);
      const store = tx.objectStore("images");
      for (const image of images) {
        const key = [mediaKey(postId), image.id];
        if (action === "remove") store.delete(key);
        else if (action === "put" && "src" in image) store.put(image.src, key);
        else {
          const request = store.get(key);
          request.onsuccess = () => {
            const url: unknown = request.result;
            if (typeof url === "string" && /^data:image\/(?:png|jpeg);base64,/.test(url)) data.set(image.id, url);
          };
        }
      }
    });
  } finally {
    db.close();
  }
  return data;
}

export async function readLocalPicture(file: File) {
  if (!/^image\/(png|jpeg|webp)$/.test(file.type)) throw new Error("请选择 JPG、PNG 或 WebP 静态图片。");
  if (file.size > 12 * 1024 * 1024) throw new Error("单张图片不能超过 12 MB。");
  // Rasterize locally, applying orientation and stripping camera / location metadata.
  const bitmap = await createImageBitmap(file);
  try {
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 2048 / Math.max(bitmap.width, bitmap.height));
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("当前浏览器无法处理图片。");
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const src = file.type === "image/jpeg" ? canvas.toDataURL("image/jpeg", 0.9) : canvas.toDataURL("image/png");
    if (!src.startsWith("data:image/") || src.length > 7 * 1024 * 1024) throw new Error("图片处理后仍过大，请压缩或改用 JPG。");
    return src;
  } finally {
    bitmap.close();
  }
}

export async function copyImage(src: string) {
  // Pass the promise during the click for browsers requiring a user gesture.
  async function png() {
    const img = new Image();
    img.src = src;
    await img.decode();
    const canvas = document.createElement("canvas");
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error();
    ctx.drawImage(img, 0, 0);
    return new Promise<Blob>((resolve, reject) => canvas.toBlob(blob => blob ? resolve(blob) : reject(), "image/png"));
  }
  if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") throw new Error();
  await navigator.clipboard.write([new ClipboardItem({ "image/png": png() })]);
}

export function imageFilename(image: StudioImage) {
  const name = image.name.replace(/\.(png|jpe?g|webp)$/i, "").replace(/[\\/:*?"<>|]/g, "").trim().slice(0, 80);
  return (name || "配图") + (image.src.startsWith("data:image/jpeg") ? ".jpg" : ".png");
}
