import { Link, Route, Routes } from 'react-router'

import { DocumentPage } from './pages/DocumentPage'
import { LibraryPage } from './pages/LibraryPage'

export function App() {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex h-14 max-w-[1500px] items-center px-4 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5 font-semibold tracking-tight">
            <img src="/favicon.svg" alt="" className="size-7" />
            DocuMind
          </Link>
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-6 sm:px-6">
        <Routes>
          <Route path="/" element={<LibraryPage />} />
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
