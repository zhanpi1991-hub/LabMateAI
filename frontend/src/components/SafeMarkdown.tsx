import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

/**
 * Report and assistant text can contain AI output or text copied from uploaded files. Loading a remote
 * image would send a request (possibly carrying project data in its address) without any click, and a
 * link can hide its destination. So images are never loaded and link addresses are shown as plain text.
 */
const components: Components = {
  img: ({ alt, src }) => <span>[image not loaded: {alt || 'no description'} {typeof src === 'string' ? `<${src}>` : ''}]</span>,
  a: ({ children, href }) => (
    <span>
      {children}
      {href && String(children) !== href ? ` <${href}>` : ''}
    </span>
  ),
}

export function SafeMarkdown({ children }: { children: string }) {
  return <Markdown remarkPlugins={[remarkGfm]} components={components}>{children}</Markdown>
}
