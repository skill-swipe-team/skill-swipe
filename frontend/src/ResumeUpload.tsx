import { useRef, useState } from "react";
import { FileText, LoaderCircle, Upload, X } from "lucide-react";

interface Props {
  hasSkills: boolean;
  busy: boolean;
  error: string;
  clearError(): void;
  submit(file: File): void;
}

export function ResumeUpload({
  hasSkills,
  busy,
  error,
  clearError,
  submit,
}: Props) {
  const [file, setFile] = useState<File | null>(null);
  const [invalid, setInvalid] = useState("");
  const input = useRef<HTMLInputElement>(null);

  async function choose(candidate: File | null) {
    let message = "";
    if (candidate) {
      if (!/\.(pdf|docx)$/i.test(candidate.name))
        message = "Поддерживаются только файлы PDF и DOCX.";
      else if (candidate.size === 0) message = "Файл пуст. Выбери другой файл.";
      else if (candidate.size > 5 * 1024 * 1024)
        message = "Файл слишком большой. Максимальный размер — 5 МБ.";
    }
    clearError();
    setInvalid(message);
    setFile(null);
    const picker = input.current;
    if (!picker) return;
    if (!candidate || message) {
      picker.value = "";
      return;
    }
    try {
      // Keep a bounded in-memory copy independent of the WebView's file picker.
      const bytes = await candidate.arrayBuffer();
      if (input.current === picker && picker.files?.[0] === candidate) {
        setFile(new File([bytes], candidate.name, { type: candidate.type }));
      }
    } catch {
      if (input.current === picker && picker.files?.[0] === candidate) {
        setInvalid(
          "Не удалось открыть выбранный файл. Сохрани его на устройство и выбери ещё раз.",
        );
        picker.value = "";
      }
    }
  }

  if (busy)
    return (
      <section className="panel pending" role="status">
        <LoaderCircle className="spin" size={32} />
        <h2>Анализируем резюме</h2>
        <p>Ищем профессиональные навыки в документе</p>
      </section>
    );
  return (
    <section className="panel">
      <input
        hidden
        ref={input}
        type="file"
        accept=".pdf,.docx"
        aria-label="Файл резюме"
        onChange={(event) => {
          const selected = event.target.files?.[0];
          if (selected) choose(selected);
        }}
      />
      {file ? (
        <div className="chosen">
          <span className="tile-icon violet">
            <FileText />
          </span>
          <div>
            <strong>{file.name}</strong>
            <p>
              {new Intl.NumberFormat("ru", { maximumFractionDigits: 1 }).format(
                Math.max(0.1, file.size / 1024),
              )}{" "}
              КБ
            </p>
          </div>
          <button
            className="remove"
            aria-label="Удалить файл"
            onClick={() => choose(null)}
          >
            <X size={20} />
          </button>
        </div>
      ) : (
        <div className="picker">
          <span className="tile-icon violet">
            <FileText size={25} />
          </span>
          <h2>Выбери файл резюме</h2>
          <p>PDF или DOCX, до 5 МБ</p>
          <button className="secondary" onClick={() => input.current?.click()}>
            <Upload size={17} />
            Выбрать файл
          </button>
        </div>
      )}
      {(invalid || error) && (
        <p className="problem" role="alert">
          {invalid || error}
        </p>
      )}
      <p>
        Мы не сохраняем исходный файл резюме. После обработки в профиле
        останутся только найденные навыки.
      </p>
      {hasSkills && (
        <p className="notice">
          После успешной обработки нового резюме сохранённые навыки будут
          заменены.
        </p>
      )}
      <button
        className="primary"
        disabled={!file}
        onClick={() => file && submit(file)}
      >
        Извлечь навыки
      </button>
    </section>
  );
}
