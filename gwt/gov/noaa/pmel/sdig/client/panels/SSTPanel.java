package gov.noaa.pmel.sdig.client.panels;

import gov.noaa.pmel.sdig.client.Constants;
import gov.noaa.pmel.sdig.shared.bean.Variable;

import java.util.Arrays;
import java.util.Collections;

/**
 * Created by lk
 */
public class SSTPanel extends RequiredVariablePanel {
    public SSTPanel() {
        super(Constants.SECTION_SST);
        showTable = false;
        heading.setText("Enter Salinity Measurement Information");
    }

}
