import { Link, NavLink, Route, Routes } from 'react-router'

import { useAnswer } from './answer'
import { AskPage } from './pages/AskPage'
import { CollectionsPage } from './pages/CollectionsPage'
import { DocumentPage } from './pages/DocumentPage'
import { IndexPage } from './pages/IndexPage'
import { LibraryPage } from './pages/LibraryPage'
import { SearchPage } from './pages/SearchPage'

export function App() {
  const answer = useAnswer()
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex h-14 max-w-[1500px] items-center px-4 sm:px-6">
          <Link to="/" className="flex shrink-0 items-center gap-2.5 font-semibold tracking-tight">
            <img src="/favicon.svg" alt="" className="size-7" />
            DocuMind
          </Link>
          <nav className="ml-3 flex h-full gap-1 overflow-x-auto text-sm sm:ml-8" aria-label="Main">
            {[
              ['/', 'Library'],
              ['/collections', 'Collections'],
              ['/search', 'Search'],
              ['/ask', 'Ask'],
              ['/index', 'Index'],
            ].map(([to, label]) => (
              <NavLink
                key={to}
                to={to!}
                end
                className={({ isActive }) =>
                  `flex items-center border-b-2 px-2 font-medium sm:px-3 ${
                    isActive
                      ? 'border-accent text-accent'
                      : 'border-transparent text-muted hover:text-ink'
                  }`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-6 sm:px-6">
        <Routes>
          <Route path="/" element={<LibraryPage />} />
          <Route path="/collections" element={<CollectionsPage />} />
          <Route path="/ask" element={<AskPage {...answer} />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/index" element={<IndexPage />} />
          <Route path="/documents/:id" element={<DocumentPage />} />
          <Route
            path="*"
            element={
              <p>
                This page does not exist.{' '}
                <Link to="/" className="text-accent underline">
                  Go to the library
                </Link>
              </p>
            }
          />
        </Routes>
      </main>
    </div>
  )
}
