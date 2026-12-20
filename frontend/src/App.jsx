import { Route, HashRouter as Router, Routes } from "react-router-dom";
import Accommodation from "./components/Accommodation/Accommodation";
import AdminPanel from "./components/AdminPanel/AdminPanel";

import Container from "./components/Container/Container";
import EditParticipants from "./components/EditParticipants/EditParticipants";
import EditProgram from "./components/EditProgram/EditProgram";
import EditProgramInfo from "./components/EditProgramInfo/EditProgramInfo";
import EditWebInfo from "./components/EditWebInfo/EditWebInfo";
import EditWebInfoAccommodation from "./components/EditWebInfoAccommodation/EditWebInfoAccommodation";
import EditWebInfoFooter from "./components/EditWebInfoFooter/EditWebInfoFooter";
import EditWebInfoHiking from "./components/EditWebInfoHiking/EditWebInfoHiking";
import EditWebInfoHome from "./components/EditWebInfoHome/EditWebInfoHome";
import EditWebInfoRegistration from "./components/EditWebInfoRegistration/EditWebInfoRegistration";
import EditWebInfoSponsors from "./components/EditWebInfoSponsors/EditWebInfoSponsors";
import EditWebInfoVenue from "./components/EditWebInfoVenue/EditWebInfoVenue";
import Footer from "./components/Footer/Footer";
import Header from "./components/Header/Header";
import Hiking from "./components/Hiking/Hiking";
import { useConferenceExists } from "./components/hooks/useConferenceExists";
import Landing from "./components/Landing/Landing";
import NotFound from "./components/NotFound/NotFound";
import NotificationCentre from "./components/NotificationCentre/NotificationCentre";
import OAuthCallback from "./components/OAuthCallback/OAuthCallback";
import PageLayout from "./components/PageLayout/PageLayout";
import ParticipantsInfo from "./components/ParticipantsInfo/ParticipantsInfo";
import ProtectedRoute from "./components/ProtectedRoute/ProtectedRoute";
import Loader from "./components/ui/Loader/Loader";
import ScrollToTop from "./components/ui/ScrollToTop";
import Venue from "./components/Venue/Venue";
import AbstractsPage from "./pages/AbstractsPage";
import HomePage from "./pages/HomePage";
import Participants from "./pages/ParticipantsPage";
import ProgramPage from "./pages/ProgramPage";
import RegistrationPage from "./pages/RegistrationPage";
import TrackingPage from "./pages/TrackingPage";
import { getConferenceSlug, isOAuthCallbackPath } from "./utils/conferenceSlug";

export default function App() {
  // The OAuth callback is a bare PATH-level route before the conference
  // shell: it lives outside HashRouter and carries no conference slug.
  if (isOAuthCallbackPath()) {
    return <OAuthCallback />;
  }
  return <ConferenceApp />;
}

function ConferenceApp() {
  const slug = getConferenceSlug();
  const conferenceState = useConferenceExists();

  // Landing renders bare — conference chrome is per-conference only.
  // A path slug that matches no real conference ALSO renders the landing
  // page, with a not-found banner naming the slug: every scoped API call
  // would 404 and the component fallbacks would otherwise fake a "ghost"
  // conference.
  if (slug === null) {
    return <Landing />;
  }

  if (conferenceState === "absent") {
    return <Landing unknownSlug={slug} />;
  }

  if (conferenceState === "unknown") {
    return <Loader />;
  }

  return (
    <Router>
      <ScrollToTop />
      <Container>
        <Header />
        <PageLayout>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/participants" element={<Participants />} />
            <Route path="/abstracts" element={<AbstractsPage />} />
            <Route path="/registration" element={<RegistrationPage />} />
            <Route path="/track/:trackingToken" element={<TrackingPage />} />
            <Route path="/program" element={<ProgramPage />} />
            <Route path="/venue" element={<Venue />} />
            <Route path="/accommodation" element={<Accommodation />} />
            <Route path="/hiking" element={<Hiking />} />
            {/* Protected Admin Routes */}
            <Route
              path="/admin-panel"
              element={
                <ProtectedRoute>
                  <AdminPanel />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/participants-info"
              element={
                <ProtectedRoute>
                  <ParticipantsInfo />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-participants"
              element={
                <ProtectedRoute>
                  <EditParticipants />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/notifications"
              element={
                <ProtectedRoute>
                  <NotificationCentre />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-program"
              element={
                <ProtectedRoute>
                  <EditProgram />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-program/info"
              element={
                <ProtectedRoute>
                  <EditProgramInfo />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info"
              element={
                <ProtectedRoute>
                  <EditWebInfo />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info/home"
              element={
                <ProtectedRoute>
                  <EditWebInfoHome />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info/registration"
              element={
                <ProtectedRoute>
                  <EditWebInfoRegistration />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info/sponsors"
              element={
                <ProtectedRoute>
                  <EditWebInfoSponsors />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info/venue"
              element={
                <ProtectedRoute>
                  <EditWebInfoVenue />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info/accommodation"
              element={
                <ProtectedRoute>
                  <EditWebInfoAccommodation />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info/hiking"
              element={
                <ProtectedRoute>
                  <EditWebInfoHiking />
                </ProtectedRoute>
              }
            />
            <Route
              path="/admin-panel/edit-web-info/footer"
              element={
                <ProtectedRoute>
                  <EditWebInfoFooter />
                </ProtectedRoute>
              }
            />
            {/* Catch-all: unmatched conference hash routes */}
            <Route path="*" element={<NotFound />} />
          </Routes>
        </PageLayout>
        <Footer />
      </Container>
    </Router>
  );
}
