import React, { useMemo, useRef, useState } from 'react';
import { Alert, KeyboardAvoidingView, Modal, Platform, SafeAreaView, StatusBar, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import * as SecureStore from 'expo-secure-store';
import { WebView } from 'react-native-webview';

const TARGET = 'https://protrader247.com/sport';

export default function App() {
  const [showLogin, setShowLogin] = useState(false);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [webVisible, setWebVisible] = useState(false);
  const [status, setStatus] = useState('Ready');
  const web = useRef(null);

  const injected = useMemo(() => `
    (function () {
      var USER = ${JSON.stringify(username)};
      var PASS = ${JSON.stringify(password)};
      if (!USER || !PASS || window.__ctAutoLoginInstalled) return true;
      window.__ctAutoLoginInstalled = true;
      var submitted = false;
      var clickedLogin = false;
      function visible(el) {
        return !!el && !!el.getClientRects().length &&
          getComputedStyle(el).display !== 'none' &&
          getComputedStyle(el).visibility !== 'hidden';
      }
      function label(el) {
        return ((el && (el.innerText || el.value || el.textContent)) || '')
          .replace(/\\s+/g, ' ').trim().toUpperCase();
      }
      function setValue(el, value) {
        var proto = el;
        while (proto && !Object.getOwnPropertyDescriptor(proto, 'value')) proto = Object.getPrototypeOf(proto);
        var desc = proto && Object.getOwnPropertyDescriptor(proto, 'value');
        if (desc && desc.set) desc.set.call(el, value); else el.value = value;
        el.dispatchEvent(new Event('input', { bubbles: true }));
        el.dispatchEvent(new Event('change', { bubbles: true }));
      }
      function attempt() {
        if (submitted) return;
        var candidates = Array.from(document.querySelectorAll(
          '.loginModal, .modal.show, [role="dialog"], .modal-dialog, form'
        ));
        var modal = candidates.find(function (root) {
          return visible(root) &&
            root.querySelector('input#username, input[placeholder*="username" i], input[autocomplete="username"]') &&
            root.querySelector('input[type="password"], input[placeholder*="password" i]');
        });
        if (!modal) {
          if (!clickedLogin) {
            var openButton = Array.from(document.querySelectorAll('button,a,[role="button"]'))
              .find(function (el) { return visible(el) && ['LOGIN','LOG IN'].includes(label(el)); });
            if (openButton) { clickedLogin = true; openButton.click(); }
          }
          return;
        }
        var userField = modal.querySelector('input#username, input[placeholder*="username" i], input[autocomplete="username"], input[type="email"], input[type="text"]');
        var passField = modal.querySelector('input[placeholder*="password" i], input[autocomplete="current-password"], input[type="password"]');
        if (!userField || !passField) return;
        setValue(userField, USER);
        setValue(passField, PASS);
        var submit = Array.from(modal.querySelectorAll('button,input[type="submit"],[role="button"],a'))
          .find(function (el) { return visible(el) && !el.disabled && ['LOGIN','LOG IN'].includes(label(el)); });
        if (submit) { submitted = true; submit.click(); }
      }
      attempt();
      var timer = setInterval(function () { try { attempt(); } catch (e) {} if (submitted) clearInterval(timer); }, 650);
      setTimeout(function () { clearInterval(timer); }, 120000);
      new MutationObserver(function () { if (!submitted) { try { attempt(); } catch (e) {} } })
        .observe(document.documentElement, { childList: true, subtree: true });
    })();
    true;
  `, [username, password]);

  async function begin() {
    try {
      const savedUser = await SecureStore.getItemAsync('ct_username');
      const savedPass = await SecureStore.getItemAsync('ct_password');
      if (savedUser && savedPass) {
        setUsername(savedUser); setPassword(savedPass);
        setStatus('Opening ProTrader247…'); setWebVisible(true);
      } else {
        setUsername(''); setPassword(''); setShowLogin(true);
      }
    } catch (e) { Alert.alert('Secure storage error', String(e)); }
  }

  async function saveAndOpen() {
    const u = username.trim();
    if (!u || !password) { Alert.alert('Missing details', 'Enter both username and password.'); return; }
    try {
      await SecureStore.setItemAsync('ct_username', u);
      await SecureStore.setItemAsync('ct_password', password);
      setShowLogin(false); setStatus('Opening ProTrader247…'); setWebVisible(true);
    } catch (e) { Alert.alert('Could not save credentials', String(e)); }
  }

  return (
    <SafeAreaView style={styles.safe}>
      <StatusBar barStyle="light-content" backgroundColor="#101b2c" />
      {!webVisible ? (
        <View style={styles.home}>
          <Text style={styles.brand}>CRICTRADER</Text>
          <Text style={styles.caption}>ProTrader quick login</Text>
          <TouchableOpacity style={styles.button} onPress={begin} activeOpacity={0.85}>
            <Text style={styles.buttonText}>PROTRADER LOGIN</Text>
          </TouchableOpacity>
        </View>
      ) : (
        <View style={styles.browser}>
          <View style={styles.status}><Text style={styles.statusText}>{status}</Text><TouchableOpacity onPress={() => { setWebVisible(false); setStatus('Ready'); }}><Text style={styles.close}>CLOSE</Text></TouchableOpacity></View>
          <WebView ref={web} source={{ uri: TARGET }} javaScriptEnabled domStorageEnabled sharedCookiesEnabled thirdPartyCookiesEnabled
            setSupportMultipleWindows={false} injectedJavaScript={injected}
            onLoadStart={() => setStatus('Loading ProTrader247…')}
            onLoadEnd={() => { setStatus('Page loaded — checking login…'); web.current?.injectJavaScript(injected); }}
            onNavigationStateChange={() => { web.current?.injectJavaScript(injected); }}
            onError={(e) => setStatus('Website loading error: ' + e.nativeEvent.description)}
          />
        </View>
      )}
      <Modal visible={showLogin} transparent animationType="fade" onRequestClose={() => setShowLogin(false)}>
        <KeyboardAvoidingView style={styles.overlay} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
          <View style={styles.dialog}>
            <Text style={styles.dialogTitle}>ProTrader Login</Text>
            <Text style={styles.dialogHint}>Credentials are encrypted and stored on this phone.</Text>
            <TextInput style={styles.input} placeholder="Username" placeholderTextColor="#8994a5" autoCapitalize="none" value={username} onChangeText={setUsername} />
            <TextInput style={styles.input} placeholder="Password" placeholderTextColor="#8994a5" secureTextEntry value={password} onChangeText={setPassword} />
            <TouchableOpacity style={styles.button} onPress={saveAndOpen}><Text style={styles.buttonText}>SAVE & LOGIN</Text></TouchableOpacity>
            <TouchableOpacity onPress={() => setShowLogin(false)}><Text style={styles.cancel}>CANCEL</Text></TouchableOpacity>
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#101b2c' },
  home: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: 28 },
  brand: { color: '#fff', fontSize: 30, fontWeight: '800', letterSpacing: 2 },
  caption: { color: '#aab6c8', marginTop: 10, marginBottom: 34, fontSize: 14 },
  button: { backgroundColor: '#246bfe', borderRadius: 12, minHeight: 56, width: '100%', alignItems: 'center', justifyContent: 'center', paddingHorizontal: 18 },
  buttonText: { color: '#fff', fontWeight: '800', fontSize: 16, letterSpacing: 0.5 },
  browser: { flex: 1, backgroundColor: '#fff' },
  status: { height: 42, backgroundColor: '#101b2c', paddingHorizontal: 12, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  statusText: { color: '#d7e1ef', fontSize: 12 },
  close: { color: '#8db2ff', fontWeight: '700', padding: 8 },
  overlay: { flex: 1, justifyContent: 'center', backgroundColor: 'rgba(0,0,0,0.65)', padding: 22 },
  dialog: { backgroundColor: '#18263b', borderRadius: 16, padding: 22 },
  dialogTitle: { color: '#fff', fontSize: 21, fontWeight: '800', marginBottom: 8 },
  dialogHint: { color: '#b8c3d3', fontSize: 13, marginBottom: 16 },
  input: { backgroundColor: '#0f1929', borderRadius: 9, padding: 14, color: '#fff', marginBottom: 12, borderWidth: 1, borderColor: '#35445c' },
  cancel: { color: '#b8c3d3', textAlign: 'center', marginTop: 16, fontWeight: '700' }
});
