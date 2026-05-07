const { app, BrowserWindow, ipcMain } = require('electron');
const path = require('path');
const fs = require('fs');

let mainWindow;
let stateFileWatcher = null;

function createWindow() {
  const winOpts = {
    width: 400,
    height: 140,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    maximizable: false,
    minimizable: false,
    fullscreenable: false,
    webPreferences: {
      nodeIntegration: true,
      contextIsolation: false
    }
  };
  
  // Set as notification window on Linux to exclude from Alt+Tab
  if (process.platform === 'linux') {
    winOpts.type = 'notification';
  }
  
  mainWindow = new BrowserWindow(winOpts);

  // Position window at bottom-right
  const { screen } = require('electron');
  const primaryDisplay = screen.getPrimaryDisplay();
  const { width, height } = primaryDisplay.workAreaSize;
  
  mainWindow.setPosition(width - 420, height - 160);

  // Don't force visibility on all workspaces to avoid Alt+Tab appearance
  mainWindow.setVisibleOnAllWorkspaces(false);

  mainWindow.loadFile('renderer/index.html');

  // Start with mouse events ignored since overlay starts hidden
  mainWindow.setIgnoreMouseEvents(true);

  // Hide from dock on macOS
  if (process.platform === 'darwin') {
    app.dock.hide();
  }
}

function adjustWindowForInputMode(isInputMode) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  
  const { screen } = require('electron');
  const primaryDisplay = screen.getPrimaryDisplay();
  const { width, height } = primaryDisplay.workAreaSize;
  
  if (isInputMode) {
    // Expand window for input mode
    mainWindow.setSize(400, 180);
    mainWindow.setPosition(width - 420, height - 200);
    
    // Allow focus when user needs to type (but only if currently not focusable)
    if (!mainWindow.isFocusable()) {
      mainWindow.setFocusable(true);
    }
    
    // Force window to front and focus when entering input mode
    mainWindow.show();
    mainWindow.focus();
    mainWindow.moveTop();
    
    // On macOS, also try to activate the app
    if (process.platform === 'darwin') {
      app.focus({ steal: true });
    }
  } else {
    // Normal size
    mainWindow.setSize(400, 140);
    mainWindow.setPosition(width - 420, height - 160);
    
    // Prevent focus to avoid appearing in Alt+Tab when idle (but only if currently focusable)
    if (mainWindow.isFocusable()) {
      mainWindow.setFocusable(false);
    }
  }
}

function startStateFileWatcher() {
  const stateFilePath = path.join(__dirname, 'overlay_state.json');
  
      // Watch for changes to the state file
    try {
      stateFileWatcher = fs.watchFile(stateFilePath, { interval: 100 }, () => {
        try {
          if (fs.existsSync(stateFilePath)) {
            const stateData = fs.readFileSync(stateFilePath, 'utf8');
            const state = JSON.parse(stateData);
            
            // Adjust window size based on input mode
            adjustWindowForInputMode(state.isWaitingForInput);
            
            // Control mouse event passthrough based on visibility
            if (mainWindow && !mainWindow.isDestroyed()) {
              const shouldIgnoreMouse = !state.isVisible;
              mainWindow.setIgnoreMouseEvents(shouldIgnoreMouse);
              
              // Send update to renderer
              try {
                mainWindow.webContents.send('status-update', state);
              } catch (ipcError) {
                if (ipcError.code === 'EPIPE' || ipcError.message.includes('write EPIPE')) {
                  console.log('IPC pipe closed, renderer may be restarting');
                } else {
                  console.error('Error sending IPC update:', ipcError);
                }
              }
            }
          }
        } catch (error) {
          console.error('Error reading state file:', error);
        }
      });
    
    console.log('Watching for Python state updates...');
    
    // Try to read initial state if file exists
    if (fs.existsSync(stateFilePath)) {
      try {
        const stateData = fs.readFileSync(stateFilePath, 'utf8');
        const state = JSON.parse(stateData);
        
        // Wait a moment for renderer to be ready, then send initial state
        setTimeout(() => {
          if (mainWindow && !mainWindow.isDestroyed()) {
            adjustWindowForInputMode(state.isWaitingForInput);
            
            // Control mouse event passthrough based on initial visibility
            const shouldIgnoreMouse = !state.isVisible;
            mainWindow.setIgnoreMouseEvents(shouldIgnoreMouse);
            
            mainWindow.webContents.send('status-update', state);
          }
        }, 1000);
      } catch (error) {
        console.error('Error reading initial state file:', error);
      }
    }
    
  } catch (error) {
    console.error('Error setting up state file watcher:', error);
  }
}

function stopStateFileWatcher() {
  if (stateFileWatcher) {
    const stateFilePath = path.join(__dirname, 'overlay_state.json');
    fs.unwatchFile(stateFilePath);
    stateFileWatcher = null;
    console.log('Stopped watching state file');
  }
}

app.whenReady().then(() => {
  createWindow();
  
  // Start watching for Python state updates
  startStateFileWatcher();
});

app.on('window-all-closed', () => {
  stopStateFileWatcher();
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('activate', () => {
  if (BrowserWindow.getAllWindows().length === 0) {
    createWindow();
  }
});

app.on('before-quit', () => {
  stopStateFileWatcher();
});

// IPC for receiving updates from background process (keep for backwards compatibility)
ipcMain.on('update-status', (event, data) => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('status-update', data);
  }
});

// IPC handler for focus requests from renderer
ipcMain.on('request-focus', () => {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.show();
    mainWindow.focus();
    mainWindow.moveTop();
    
    // On macOS, also try to activate the app
    if (process.platform === 'darwin') {
      app.focus({ steal: true });
    }
  }
}); 