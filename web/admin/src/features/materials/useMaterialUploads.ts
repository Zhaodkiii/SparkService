import { reactive, type Ref } from "vue";
import { prepareMaterialImage, putImageToOSS } from "./materialImageUpload";
import { rememberUpload, createUploadLimiter } from "./materialUploadTasks";
import http from "../../api/http";
import { endpoints } from "../../api/endpoints";
export function useMaterialUploads({
  error,
  draft,
  selected,
  uploads,
  accountID,
  images,
  itemIndex,
  dirty,
  addItem,
  session,
  disposed,
}: {
  error: Ref<string>;
  draft: Ref<any>;
  selected: Ref<any>;
  uploads: Ref<any[]>;
  accountID: Readonly<Ref<string>>;
  images: Ref<Record<string, any>>;
  itemIndex: Ref<Record<number, any>>;
  dirty: Ref<boolean>;
  addItem: (item: any) => void;
  session: () => number;
  disposed: () => boolean;
}) {
  const base = endpoints.materials;
  const uploadLimit = createUploadLimiter(3);
  async function uploadFiles(event: Event, purpose: string) {
    const input = event.target as HTMLInputElement;
    const files = Array.from(input.files || []);
    if (files.length > 100) {
      error.value = "一次最多 100 个文件";
      input.value = "";
      return;
    }
    if (
      purpose === "preview" &&
      draft.value.previews.length + files.length > 8
    ) {
      error.value = "展示图最多 8 张";
      input.value = "";
      return;
    }
    if (
      ["sticker", "background"].includes(purpose) &&
      draft.value.items.length + files.length > 500
    ) {
      error.value = "每包最多 500 张素材";
      input.value = "";
      return;
    }
    const tasks = files.map((file) =>
      reactive({
        file,
        name: file.name,
        purpose,
        state: "queued",
        error: "",
        progress: 0,
        libraryID: selected.value.id,
        editSession: session(),
        createdAt: Date.now(),
      }),
    );
    uploads.value.push(...tasks);
    input.value = "";
    await Promise.all(tasks.map((task) => runUpload(task)));
  }

  async function runUpload(task: any) {
    if (task.running) return;
    task.running = true;
    await uploadLimit(async () => {
      if (disposed()) {
        task.running = false;
        return;
      }
      task.error = "";
      try {
        if (!task.uploadID) {
          if (!task.file) throw new Error("原文件未完成上传，请重新选择文件");
          task.state = "processing";
          task.prepared ||= await prepareMaterialImage(task.file, task.purpose);
          if (disposed()) return;
          if (
            !task.transfer ||
            new Date(task.transfer.expires_at).getTime() <= Date.now()
          ) {
            task.transfer = await http.post(base + "uploads/", {
              purpose: task.purpose,
              name: task.name,
              ...task.prepared.metadata,
            });
            task.originalUploaded = false;
            task.thumbnailUploaded = false;
          }
          task.state = "uploading";
          if (!task.originalUploaded) {
            await putImageToOSS(
              task.transfer.uploads.original,
              task.prepared.original,
              (value) => {
                task.progress = Math.round(value * 80);
              },
            );
            task.originalUploaded = true;
          }
          if (!task.thumbnailUploaded) {
            await putImageToOSS(
              task.transfer.uploads.thumbnail,
              task.prepared.thumbnail,
              (value) => {
                task.progress = 80 + Math.round(value * 20);
              },
            );
            task.thumbnailUploaded = true;
          }
          task.uploadID = task.transfer.id;
          delete task.prepared;
          delete task.transfer;
          if (!task.replacement) rememberUpload(accountID.value, task);
        }
        task.state = "confirming";
        const status: any = await http.post(
          base + `uploads/${task.uploadID}/complete/`,
          {},
        );
        if (status.state !== "verified" || !status.resource)
          throw new Error("文件确认尚未完成，请重试确认");
        if (task.replacement) {
          task.state = "verified";
          task.progress = 100;
          return;
        }
        const item =
          task.purpose === "sticker" || task.purpose === "background"
            ? await http.post<unknown, any>(base + "materials/", {
                upload_id: task.uploadID,
                name: task.name.replace(/\.[^.]+$/, ""),
                kind:
                  task.purpose === "background" ? "background" : "illustration",
                subcategory:
                  task.purpose === "background" ? "paper_texture" : "object",
              })
            : null;
        if (
          disposed() ||
          selected.value?.id !== task.libraryID ||
          session() !== task.editSession
        )
          throw new Error("文件已确认并保留，请重新打开原包后重试加入草稿");
        images.value[status.resource.resource_id] = status.resource;
        task.attachedResource = status.resource.resource_id;
        if (task.purpose === "cover")
          draft.value.cover = status.resource.resource_id;
        else if (task.purpose === "preview") {
          if (!draft.value.previews.includes(status.resource.resource_id)) {
            if (draft.value.previews.length >= 8)
              throw new Error("展示图已满 8 张，请移除旧图后重试加入");
            draft.value.previews.push(status.resource.resource_id);
          }
        } else if (item) {
          if (
            !draft.value.items.some(
              (i: any) => itemIndex.value[i.revision]?.id === item.id,
            )
          ) {
            if (draft.value.items.length >= 500)
              throw new Error("素材已保存到全局库，但本包已达 500 张上限");
            addItem(item);
          }
          task.attachedRevision = item.revision;
        }
        dirty.value = true;
        task.state = "verified";
        task.progress = 100;
        rememberUpload(accountID.value, task);
      } catch (e: any) {
        task.state = "failed";
        task.error = e.message || "上传失败，请重试";
      } finally {
        task.running = false;
      }
    });
  }

  return { uploadFiles, runUpload };
}
