import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ArtifactPreviewModal } from "../src/components/ArtifactPreviewModal";
import { Composer } from "../src/components/Composer";

describe("Phase 5 uploads, privacy reminder, and artifact preview", () => {
  it("validates file limits and unsupported extensions, and shows privacy hint", async () => {
    const onValidationNotice = vi.fn();
    const onUploadFiles = vi.fn().mockResolvedValue(undefined);

    render(
      <Composer
        value=""
        onChange={vi.fn()}
        attachments={[]}
        onAddAttachments={vi.fn()}
        onUploadFiles={onUploadFiles}
        onRemoveAttachment={vi.fn()}
        onSend={vi.fn()}
        onStop={vi.fn()}
        isStreaming={false}
        onVoicePlaceholder={vi.fn()}
        onValidationNotice={onValidationNotice}
      />
    );

    expect(
      screen.getByText(/Free tier: avoid uploading confidential or sensitive documents/i)
    ).toBeInTheDocument();

    const input = screen.getByTestId("file-upload-input") as HTMLInputElement;

    // Unsupported extension rejected
    const badFile = new File(["binary"], "malware.exe", { type: "application/octet-stream" });
    fireEvent.change(input, { target: { files: [badFile] } });
    expect(onValidationNotice).toHaveBeenCalledWith(
      expect.stringContaining("not supported")
    );
    expect(onUploadFiles).not.toHaveBeenCalled();

    // Oversized file (>10 MB) rejected
    const bigFile = new File([new Uint8Array(10 * 1024 * 1024 + 1)], "huge.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(input, { target: { files: [bigFile] } });
    expect(onValidationNotice).toHaveBeenCalledWith(
      expect.stringContaining("10 MB per-file limit")
    );

    // Valid upload forwarded to onUploadFiles
    const validFile = new File(["hello"], "notes.md", { type: "text/markdown" });
    fireEvent.change(input, { target: { files: [validFile] } });
    expect(onUploadFiles).toHaveBeenCalledWith([validFile]);
  });

  it("renders image attachment thumbnail and triggers preview modal", async () => {
    const user = userEvent.setup();
    const onPreviewAttachment = vi.fn();

    render(
      <Composer
        value=""
        onChange={vi.fn()}
        attachments={[
          {
            id: "att-img-1",
            filename: "diagram.png",
            content_type: "image/png",
            size_bytes: 2048,
            is_image: true,
            preview_url: "/api/files/att-img-1/preview",
          },
        ]}
        onAddAttachments={vi.fn()}
        onPreviewAttachment={onPreviewAttachment}
        onRemoveAttachment={vi.fn()}
        onSend={vi.fn()}
        onStop={vi.fn()}
        isStreaming={false}
        onVoicePlaceholder={vi.fn()}
        onValidationNotice={vi.fn()}
      />
    );

    const img = document.querySelector("img.attachment-thumb") as HTMLImageElement;
    expect(img).not.toBeNull();
    expect(img.getAttribute("src")).toBe("/api/files/att-img-1/preview");

    await user.click(screen.getByText("diagram.png"));
    expect(onPreviewAttachment).toHaveBeenCalledTimes(1);
  });

  it("renders sanitized Markdown inside ArtifactPreviewModal with Download button", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();

    const { container } = render(
      <ArtifactPreviewModal
        artifact={{
          id: "art-1",
          filename: "ER_Summary.md",
          mime_type: "text/markdown",
          size_bytes: 64,
          content: "# ER Summary\n\nSafe text <script>alert(1)</script>",
          download_url: "/api/artifacts/art-1/download",
        }}
        onClose={onClose}
      />
    );

    expect(screen.getByRole("dialog", { name: "Preview ER_Summary.md" })).toBeInTheDocument();
    expect(screen.getByText(/Safe text/)).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByRole("button", { name: "Download" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Close preview" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
