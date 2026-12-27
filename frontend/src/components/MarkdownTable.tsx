function cells(line: string): string[] {
  return line
    .trim()
    .replace(/^\||\|$/g, '')
    .split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replaceAll('\\|', '|'))
}

/** Shows a Markdown table. Cell text is always rendered as text, never as HTML. */
export function MarkdownTable({ text }: { text: string }) {
  const [header = '', , ...rows] = text.split('\n')
  return (
    <div className="overflow-x-auto">
      <table className="border-collapse text-left text-sm">
        <thead>
          <tr>
            {cells(header).map((cell, index) => (
              <th key={index} className="border border-line bg-canvas px-2.5 py-1.5 font-medium">
                {cell}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, r) => (
            <tr key={r}>
              {cells(row).map((cell, c) => (
                <td key={c} className="border border-line px-2.5 py-1.5 align-top">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
