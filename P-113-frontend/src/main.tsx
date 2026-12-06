import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { RouterProvider } from 'react-router/dom'
import { ThemeProvider } from 'next-themes'
import './index.css'
import { router } from '@/routes'
import { Toaster } from '@/components/ui/sonner'
import { QueryProvider } from '@/contexts/query-client'
import { AuthProvider } from '@/contexts/auth-context'
import { ExtractionQueueProvider } from '@/contexts/extraction-queue-context'
import ExtractionProgressWidget from '@/features/screenings/components/extraction-progress-widget'
import { InterviewGenerationQueueProvider } from '@/contexts/interview-generation-queue-context'
import InterviewGenerationProgressWidget from '@/features/interviews/interview-generation-progress-widget'
import { GoogleOAuthProvider } from '@react-oauth/google'

const googleClientId = import.meta.env.VITE_GOOGLE_CLIENT_ID

const app = (
  <QueryProvider>
    <ThemeProvider attribute="class" defaultTheme="system" enableSystem disableTransitionOnChange>
      <AuthProvider>
        <ExtractionQueueProvider>
          <InterviewGenerationQueueProvider>
            <RouterProvider router={router} />
            <ExtractionProgressWidget />
            <InterviewGenerationProgressWidget />
            <Toaster position="top-right" richColors />
          </InterviewGenerationQueueProvider>
        </ExtractionQueueProvider>
      </AuthProvider>
    </ThemeProvider>
  </QueryProvider>
)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    {googleClientId ? (
      <GoogleOAuthProvider clientId={googleClientId}>{app}</GoogleOAuthProvider>
    ) : (
      app
    )}
  </StrictMode>,
)
