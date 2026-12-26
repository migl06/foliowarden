package com.depotlive.app;

import android.os.Bundle;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(DepotNativePlugin.class);
        super.onCreate(savedInstanceState);
        BrokerData.start(this);
    }
}
