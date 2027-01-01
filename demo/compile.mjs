// Сжать код программы и её библиотек в один архив с готовым байт-кодом: так она запускается
// почти на две секунды быстрее. Байт-код делает тот же Python, который потом его выполнит.
// node compile.mjs <папка pyodide> <папка с кодом> <архив>
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [pyodide, source, target] = process.argv.slice(2).map(path => resolve(path));
const { loadPyodide } = await import(pathToFileURL(`${pyodide}/pyodide.mjs`));
const python = await loadPyodide({ indexURL: `${pyodide}/` });
python.FS.mkdirTree('/source');
python.mountNodeFS('/source', source);
try {
    python.runPython(`
import os, py_compile, zipfile

# anyio читает собственный исходный текст, поэтому остаётся текстом
AS_TEXT = ("anyio/",)
with zipfile.ZipFile("/site.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for folder, folders, files in os.walk("/source"):
        folders.sort()
        for name in sorted(files):
            path = os.path.join(folder, name)
            inside = os.path.relpath(path, "/source")
            if name.endswith(".py") and not inside.startswith(AS_TEXT):
                py_compile.compile(path, "/one.pyc", dfile=inside, doraise=True,
                                   invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
                path, inside = "/one.pyc", inside + "c"
            with open(path, "rb") as file:  # одна дата у всех файлов: одинаковый код даёт одинаковый архив
                archive.writestr(zipfile.ZipInfo(inside), file.read(), zipfile.ZIP_DEFLATED, 9)
`);
} catch (error) {
    console.error(String(error.message).slice(-2000));
    process.exit(1);
}
writeFileSync(target, python.FS.readFile('/site.zip'));
