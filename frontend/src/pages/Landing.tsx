import { BarChart3, Calculator, FileText, FlaskConical, MessageSquareText, Sparkles, Upload } from 'lucide-react'
import { Link } from 'react-router-dom'
import { HeroPlot } from '../components/HeroPlot'
import { Logo } from '../components/Logo'
import { OriginTag, ORIGINS, type Origin } from '../components/provenance'
import { ThemeToggle } from '../components/ThemeToggle'

const STEPS = [
  ['Frame the question', 'Record your research question, field and a testable hypothesis.'],
  ['Design the experiment', 'Draft variables, procedure, safety and a measurement plan, then edit every line.'],
  ['Upload your data', 'Add a CSV. LabMate checks it and reports missing values, duplicates and outliers.'],
  ['Analyze', 'Statistics, charts, a straight line against exponential decay, residuals and rates.'],
  ['Interpret with care', 'Weigh the calculated results, their limits and other explanations.'],
  ['Report', 'Edit a draft built from your records. Gaps stay marked until you fill them.'],
]

const CAPABILITIES = [
  { icon: Calculator, title: 'Data analyzer', text: 'Descriptive statistics, correlation, outlier flags, linear and exponential-decay fits, residual plots and early-versus-late rates, with each method written out.' },
  { icon: BarChart3, title: 'Charts you can check', text: 'Line, scatter, bar, histogram and correlation views built from your uploaded rows, with units on the axes and PNG or CSV export.' },
  { icon: FlaskConical, title: 'Experiment designer', text: 'An editable proposal covering variables, materials, procedure, error sources, safety and limitations. A proposal, never a validation.' },
  { icon: Sparkles, title: 'Scientific interpreter', text: 'Separates observations from interpretation and rates a hypothesis as supported, contradicted or inconclusive.' },
  { icon: MessageSquareText, title: 'Research copilot', text: 'Questions about your own project, with contextual actions such as explaining a chart or suggesting improvements.' },
  { icon: FileText, title: 'Report builder', text: 'A structured draft from your records, optional section drafts you approve before inserting, and Markdown or PDF export.' },
]

const PRINCIPLES: Origin[] = ['observed', 'calculated', 'ai', 'offline', 'hypothesis', 'limitation']

const section = 'mx-auto max-w-6xl px-5 py-16 sm:py-20'
const h2 = 'text-3xl font-bold text-heading sm:text-4xl'

export default function Landing() {
  return (
    <div className="bg-paper">
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-3 px-5 py-3">
          <Logo />
          <nav aria-label="Page" className="flex items-center gap-1 text-sm sm:gap-2">
            <a href="#how" className="btn btn-ghost btn-sm !hidden md:!inline-flex">How it works</a>
            <a href="#features" className="btn btn-ghost btn-sm !hidden md:!inline-flex">Features</a>
            <a href="#integrity" className="btn btn-ghost btn-sm !hidden md:!inline-flex">Integrity</a>
            <ThemeToggle />
            <Link to="/app" className="btn btn-secondary btn-sm">Open workspace</Link>
          </nav>
        </div>
      </header>

      <main>
        <div className="mx-auto grid max-w-6xl grid-cols-1 items-center gap-10 px-5 py-10 lg:grid-cols-[1fr_1.15fr] lg:py-16">
          <div>
            <h1 className="text-4xl font-bold leading-[1.08] text-heading sm:text-5xl xl:text-[3.4rem]">
              Your Research. Your Data. Your Discovery.
            </h1>
            <p className="mt-5 max-w-md text-lg leading-8 text-muted">
              An AI-powered scientific workspace that transforms experimental data into meaningful insights.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link to="/app" className="btn btn-primary !px-5 !py-2.5 !text-base">Start Research</Link>
              <a href="#features" className="btn btn-secondary !px-5 !py-2.5 !text-base">Explore Features</a>
            </div>
            <p className="mt-6 max-w-md text-sm text-muted">
              Calculations run in code. AI is optional and labelled. No account needed: it runs on your computer.
            </p>
          </div>
          <HeroPlot />
        </div>

        <section id="how" className="scroll-mt-4 border-y border-line bg-surface" aria-labelledby="how-title">
          <div className={section}>
            <h2 id="how-title" className={h2}>From question to report in six stages</h2>
            <p className="mt-3 max-w-2xl text-lg text-muted">Each project shows what you have, what is missing and what to do next.</p>
            <ol className="mt-10 grid gap-x-10 gap-y-8 sm:grid-cols-2 lg:grid-cols-3">
              {STEPS.map(([title, text], i) => (
                <li key={title} className="border-t border-line-strong pt-4">
                  <h3 className="text-lg font-semibold text-heading"><span className="mr-2 text-accent">{i + 1}.</span>{title}</h3>
                  <p className="mt-2 text-muted">{text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="features" className={`scroll-mt-4 ${section}`} aria-labelledby="features-title">
          <h2 id="features-title" className={h2}>A research workspace, not a chat window</h2>
          <p className="mt-3 max-w-2xl text-lg text-muted">The question, data, calculations and write-up stay together, so a measured value is never confused with a guess.</p>
          <div className="mt-10 grid gap-x-12 md:grid-cols-2">
            {CAPABILITIES.map(({ icon: Icon, title, text }) => (
              <article key={title} className="flex gap-4 border-t border-line py-6">
                <Icon className="mt-1 size-5 shrink-0 text-accent" aria-hidden />
                <div>
                  <h3 className="text-lg font-semibold text-heading">{title}</h3>
                  <p className="mt-1 text-muted">{text}</p>
                </div>
              </article>
            ))}
          </div>
          <p className="mt-4 text-sm text-muted">AI features use your own provider key when one is configured. Without it, they return clearly labelled rule-based output.</p>
        </section>

        <section id="integrity" className="scroll-mt-4 border-y border-line bg-surface" aria-labelledby="integrity-title">
          <div className={`${section} grid gap-10 lg:grid-cols-[1fr_1.2fr]`}>
            <div>
              <h2 id="integrity-title" className={h2}>AI should assist scientific reasoning, not invent discoveries</h2>
              <p className="mt-4 leading-7 text-muted">
                LabMate marks where content comes from. Live AI output is checked for certainty claims, unsupported
                significance language, causal wording, "best model" claims, citations and numbers that do not match your
                results. These checks catch common problems, not every mistake, so your judgement still decides.
              </p>
            </div>
            <ul className="grid gap-3 sm:grid-cols-2">
              {PRINCIPLES.map((origin) => (
                <li key={origin} className="rounded-lg border border-line bg-paper p-4">
                  <OriginTag origin={origin} />
                  <p className="mt-2 text-sm text-muted">{ORIGINS[origin].help}</p>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section className={`${section} text-center`} aria-labelledby="cta-title">
          <h2 id="cta-title" className={h2}>Bring a question. Leave with a record you can check.</h2>
          <p className="mx-auto mt-4 max-w-xl text-lg text-muted">Start your own project, or open a sample with simulated data and walk through every stage.</p>
          <Link to="/app" className="btn btn-primary mt-7 !px-6 !py-3 !text-base"><Upload className="size-4" aria-hidden />Start Research</Link>
        </section>
      </main>

      <footer className="border-t border-line bg-surface">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 py-8 text-sm text-muted">
          <Logo />
          <p>From Scientific Curiosity to Discoveries. Built for the STEM2Connect AI Hackathon 2026.</p>
          <a href="#integrity" className="py-1 underline underline-offset-2">How LabMate handles evidence</a>
        </div>
      </footer>
    </div>
  )
}
