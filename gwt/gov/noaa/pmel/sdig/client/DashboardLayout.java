package gov.noaa.pmel.sdig.client;

import com.google.gwt.core.client.GWT;
import com.google.gwt.dom.client.*;
import com.google.gwt.event.dom.client.*;
import com.google.gwt.event.logical.shared.ValueChangeEvent;
import com.google.gwt.event.logical.shared.ValueChangeHandler;
import com.google.gwt.event.shared.EventBus;
import com.google.gwt.uibinder.client.UiBinder;
import com.google.gwt.uibinder.client.UiField;
import com.google.gwt.uibinder.client.UiHandler;
import com.google.gwt.user.client.Window;
import com.google.gwt.user.client.ui.*;
import gov.noaa.pmel.sdig.client.event.*;

import org.gwtbootstrap3.client.ui.AnchorListItem;
import org.gwtbootstrap3.client.ui.Button;
import org.gwtbootstrap3.client.ui.Column;
import org.gwtbootstrap3.client.ui.Form;
import org.gwtbootstrap3.client.ui.Input;
import org.gwtbootstrap3.client.ui.TextBox;
import org.gwtbootstrap3.client.ui.constants.IconType;

import java.util.HashMap;
import java.util.Map;

/**
 * Created by rhs on 2/27/17.
 */
public class DashboardLayout extends Composite {

    @UiField
    Anchor docLocation;

    @UiField
    Button feedbackButton;

//    @UiField
//    com.google.gwt.user.client.ui.Button searchButton;
//
//    @UiField
//    TextBox searchBox;
//
    @UiField
    Button saveNotify;

    @UiField
    Button reset;

    @UiField
    Button toggle;

    @UiField
    Column nav;

    @UiField
    Column mainColumn;

    @UiField
    Button preview;

    @UiField
    Button download;

    @UiField
    AnchorListItem investigatorsLink;

    @UiField
    AnchorListItem submittersLink;

    @UiField
    AnchorListItem citationLink;

    @UiField
    AnchorListItem timeAndLocationLink;

    @UiField
    AnchorListItem fundingLink;

    @UiField
    AnchorListItem platformsLink;

    @UiField
    AnchorListItem sstLink;

    @UiField
    AnchorListItem sspLink;

    @UiField
    AnchorListItem salLink;

    @UiField
    AnchorListItem co2Link;

    @UiField
    AnchorListItem dicLink;

    @UiField
    AnchorListItem taLink;

    @UiField
    AnchorListItem phLink;

    @UiField
    AnchorListItem pco2aLink;

    @UiField
    AnchorListItem pco2dLink;

    @UiField
    AnchorListItem genericVariableLink;

    @UiField
    Form uploadForm;

    ClientFactory clientFactory = GWT.create(ClientFactory.class);
    EventBus eventBus = clientFactory.getEventBus();

//    SimpleEventBus yellowBus = new SimpleEventBus();

    @UiField
//    ScrollPanel main;
    HTMLPanel main;

//    @UiField
//    ScrollPanel main;

    @UiField
    Input filename;

    @UiField
    Button filebutton;

    @UiField
    HTMLPanel fakeinput;

    @UiField
    TextBox faketextbox;

    @UiField
    CaptionPanel buttonBarCaption;

    Map<String, AnchorListItem> navLinksMap = new HashMap();
    String currentActiveSection = null;

    public String getCurrentActiveSection() {
        return currentActiveSection;
    }

    public void setDocumentLocation(String datasetId) {
        OAPMetadataEditor.logToConsole("Layout: (NOT) Setting document location: " + datasetId);
        if ( true )
            return;
        if ( datasetId == null ) {
            docLocation.setVisible(false);
        } else  {
            String href = Window.Location.getHref();
            if ( href.indexOf("?") > 0 ) {
                href = href.substring(0, href.indexOf("?"));
            }
            href = href + "?id=" + datasetId;
            docLocation.setHref(href);
            docLocation.setText("Document: " + href);
            docLocation.setTitle(href);
            docLocation.setVisible(true);
        }
    }

    interface DashboardLayoutUiBinder extends UiBinder<HTMLPanel, DashboardLayout> {
    }

    private static DashboardLayoutUiBinder ourUiBinder = GWT.create(DashboardLayoutUiBinder.class);

    private boolean isSocat = false;

    public DashboardLayout() {
        this(false);
    }
    public DashboardLayout(boolean asSocat) {
        initWidget(ourUiBinder.createAndBindUi(this));

        // sets all the nav link's text (possibly overriding the .ui.xml) so the are all from Constants file
        setNavLinkNames();
//          All this to push the (not currently visible) Send Feedback button to the right...
//        HorizontalPanel panel = (HorizontalPanel) feedbackButton.getParent();
//        Element panelElement = panel.getElement();
//        TableElement tableElement = (TableElement) panelElement;
//        NodeList rows = tableElement.getRows();
//        TableRowElement row = (TableRowElement)rows.getItem(0);
//        ((TableCellElement)row.getCells().getItem(0)).setAlign("right");
        this.isSocat = asSocat;
        buttonBarCaption.setCaptionHTML("Metadata");
        filename.addStyleName("disappear");
        filename.addValueChangeHandler(new ValueChangeHandler<String>() {
            @Override
            public void onValueChange(ValueChangeEvent<String> event) {
                faketextbox.setValue("");
                if( event.getValue() != null && event.getValue().length() > 0 ){
                    String file = event.getValue();
                    if ( file.contains("/") )
                        file = file.substring(file.lastIndexOf("/")+1, file.length());
                    if ( file.contains("\\") )
                        file = file.substring(file.lastIndexOf("\\")+1, file.length());
                    faketextbox.setValue(file);
                }
            }
        });
        filename.getElement().getStyle().setCursor(Style.Cursor.POINTER);
        filebutton.getElement().getStyle().setCursor(Style.Cursor.POINTER);
        filebutton.addStyleName("over");
        fakeinput.addStyleName("fakeinputposition");
//        faketextbox.addStyleName("overright");

        investigatorsLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), investigatorsLink);
            }
        });
        submittersLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), submittersLink);
            }
        });
        citationLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), citationLink);
            }
        });
        timeAndLocationLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), timeAndLocationLink);
            }
        });
        fundingLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), fundingLink);
            }
        });
        platformsLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), platformsLink);
            }
        });
        co2Link.setVisible(isSocat);
//        co2Link.addClickHandler(new ClickHandler() {
//            @Override
//            public void onClick(ClickEvent event) {
//                eventBus.fireEventFromSource(new NavLink(), co2Link);
//            }
//        });
        sstLink.setVisible(false);
        sspLink.setVisible(false); // Need to ask about this. XXX isSocat);
        salLink.setVisible(false);
        dicLink.setVisible(!isSocat);
        dicLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), dicLink);
            }
        });
        taLink.setVisible(!isSocat);
        taLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), taLink);
            }
        });
        phLink.setVisible(!isSocat);
        phLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), phLink);
            }
        });
        pco2aLink.setVisible(!isSocat);
        pco2aLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), pco2aLink);
            }
        });
        pco2dLink.setVisible(!isSocat);
        pco2dLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), pco2dLink);
            }
        });
        genericVariableLink.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                eventBus.fireEventFromSource(new NavLink(), genericVariableLink);
            }
        });
        eventBus.addHandler(SectionSave.TYPE, new SectionSaveHandler() {
            @Override
            public void onSectionSave(SectionSave event) {
//                OAPMetadataEditor.debugLog("preview:"+event);
                String section = event.getType();
                setChecked(section);
                removehighlight(section, "pill-warning"); //added ok
                removehighlight(section, "pill-danger"); //added ok
            }
        });
        eventBus.addHandler(SectionUpdater.TYPE, new SectionUpdaterHandler() {
            @Override
            public void onEvent(SectionUpdater event) {
                OAPMetadataEditor.debugLog("preview:"+event);
                String section = event.getType();
                OAPMetadataEditor.debugLog("section:"+section);
                removeIcon(section);
                removehighlight(section, "pill-warning");
                removehighlight(section, "pill-danger");
            }
        });

//        searchBox.addKeyUpHandler(new KeyUpHandler() {
//            @Override
//            public void onKeyUp(KeyUpEvent event) {
//                if (event.getNativeKeyCode() == KeyCodes.KEY_ENTER) {
//                    searchFor(searchBox.getText());
//                }
//            }
//        });
        preview.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                OAPMetadataEditor.logToConsole("preview:"+event);
                eventBus.fireEventFromSource(new SectionSave("Preview", Constants.SECTION_DOCUMENT), preview);
            }
        });
        download.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                OAPMetadataEditor.logToConsole("download:"+event);
                eventBus.fireEventFromSource(new SectionSave("Download", Constants.SECTION_DOCUMENT), download);
            }
        });
        saveNotify.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                OAPMetadataEditor.logToConsole("saveNotify:"+event);
                eventBus.fireEventFromSource(new SectionSave("Notify", Constants.SECTION_DOCUMENT), saveNotify);
            }
        });
        reset.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                OAPMetadataEditor.logToConsole("reset:"+event);
                // alert shown in OAPMetadataEditor.eventBus.clickHandler
//                showConfirmationDialog("This will clear all metadata fields.");
                eventBus.fireEventFromSource(event, reset);
            }
        });

        toggle.addClickHandler(new ClickHandler() {
            @Override
            public void onClick(ClickEvent event) {
                if ( nav.isVisible() ) {
                    nav.setVisible(false);
                    mainColumn.setSize("SM_12");
                } else {
                    nav.setVisible(true);
                    mainColumn.setSize("SM_9");
                }
            }
        });
    }

//    void searchFor(String searchText) {
//        OAPMetadataEditor.logToConsole("searchFor:"+searchText);
//        eventBus.fireEventFromSource(new Search(Constants.SEARCH, "ID"), searchBox);
//    }
    @UiHandler({"submittersLink","investigatorsLink","citationLink", "timeAndLocationLink", "fundingLink", "platformsLink",
                "sstLink", "salLink", "sspLink", "co2Link",  // CO2Common
                "dicLink", "taLink", "phLink", "pco2aLink", "pco2dLink",  // in case it gets switched to OADS view.
                "genericVariableLink"})
    public void onNavClick(ClickEvent clickEvent) {
        OAPMetadataEditor.debugLog("nav click:"+clickEvent.getSource());
        org.gwtbootstrap3.client.ui.Anchor anchor =
                (org.gwtbootstrap3.client.ui.Anchor)clickEvent.getSource();
        String navSection = anchor.getText();
        AnchorListItem navLink = navLinksMap.get(navSection);
        eventBus.fireEventFromSource(new NavLink(), navLink);

//        OAPMetadataEditor.saveDocumentChange();
    }
    private void setNavLinkNames() {
        submittersLink.setText(Constants.SECTION_SUBMITTER);
        navLinksMap.put(Constants.SECTION_SUBMITTER, submittersLink);
        investigatorsLink.setText(Constants.SECTION_INVESTIGATOR);
        navLinksMap.put(Constants.SECTION_INVESTIGATOR, investigatorsLink);
        citationLink.setText(Constants.SECTION_CITATION);
        navLinksMap.put(Constants.SECTION_CITATION, citationLink);
        timeAndLocationLink.setText(Constants.SECTION_TIMEANDLOCATION);
        navLinksMap.put(Constants.SECTION_TIMEANDLOCATION, timeAndLocationLink);
        fundingLink.setText(Constants.SECTION_FUNDING);
        navLinksMap.put(Constants.SECTION_FUNDING, fundingLink);
        platformsLink.setText(Constants.SECTION_PLATFORMS);
        navLinksMap.put(Constants.SECTION_PLATFORMS, platformsLink);
        sstLink.setText(Constants.SECTION_SST);
        navLinksMap.put(Constants.SECTION_SST, sstLink);
        sspLink.setText(Constants.SECTION_SSP);
        navLinksMap.put(Constants.SECTION_SSP, sspLink);
        salLink.setText(Constants.SECTION_SALINITY);
        navLinksMap.put(Constants.SECTION_SALINITY, salLink);
        co2Link.setText(Constants.SECTION_CO2);
        navLinksMap.put(Constants.SECTION_CO2, co2Link);
        dicLink.setText(Constants.SECTION_DIC);
        navLinksMap.put(Constants.SECTION_DIC, dicLink);
        taLink.setText(Constants.SECTION_TA);
        navLinksMap.put(Constants.SECTION_TA, taLink);
        phLink.setText(Constants.SECTION_PH);
        navLinksMap.put(Constants.SECTION_PH, phLink);
        pco2aLink.setText(Constants.SECTION_PCO2A);
        navLinksMap.put(Constants.SECTION_PCO2A, pco2aLink);
        pco2dLink.setText(Constants.SECTION_PCO2D);
        navLinksMap.put(Constants.SECTION_PCO2D, pco2dLink);
        genericVariableLink.setText(Constants.SECTION_GENERIC);
        navLinksMap.put(Constants.SECTION_GENERIC, genericVariableLink);
    }

    void setIsSocat(boolean socat) {
        isSocat = socat;
        sstLink.setVisible(false);
        sspLink.setVisible(false);
        salLink.setVisible(false);
        co2Link.setVisible(isSocat);
        dicLink.setVisible(!isSocat);
        taLink.setVisible(!isSocat);
        phLink.setVisible(!isSocat);
        pco2aLink.setVisible(!isSocat);
        pco2dLink.setVisible(!isSocat);
    }
    boolean isSocat() { return isSocat; }

    public static boolean showConfirmationDialog(String msg) {
        return false;
    }
    public void uncheck(String section) {
        if (section.equals(Constants.SECTION_DOCUMENT)) {
            return;
        } else if ( section.equals(Constants.SECTION_INVESTIGATOR) ) {
            investigatorsLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_SUBMITTER) ) {
            submittersLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_CITATION) ) {
            citationLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_TIMEANDLOCATION) ) {
            timeAndLocationLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_FUNDING) ) {
            fundingLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PLATFORMS) ) {
            platformsLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_DIC)) {
            dicLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_TA) ) {
            taLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PH) ) {
            phLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PCO2A) ) {
            pco2aLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PCO2D) ) {
            pco2dLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_GENERIC) ) {
            genericVariableLink.setIcon(null);
        }
    }
    public void setChecked(String section) {
        setIcon(section, IconType.CHECK);
    }

    public void setIcon(String section, IconType icon) {
        if (section.equals(Constants.SECTION_DOCUMENT)) {
            return;
        } else if ( section.equals(Constants.SECTION_INVESTIGATOR) ) {
            investigatorsLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_SUBMITTER) ) {
            submittersLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_CITATION) ) {
            citationLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_TIMEANDLOCATION) ) {
            timeAndLocationLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_FUNDING) ) {
            fundingLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_PLATFORMS) ) {
            platformsLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_DIC)) {
            dicLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_TA) ) {
            taLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_PH) ) {
            phLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_CO2) ) {
            co2Link.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_PCO2A) ) {
            pco2aLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_PCO2D) ) {
            pco2dLink.setIcon(IconType.CHECK);
        } else if ( section.equals(Constants.SECTION_GENERIC) ) {
            genericVariableLink.setIcon(IconType.CHECK);
        }
    }

    public void removeIcon(String section) {
        if (section.equals(Constants.SECTION_DOCUMENT)) {
            return;
        } else if ( section.equals(Constants.SECTION_INVESTIGATOR) ) {
            investigatorsLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_SUBMITTER) ) {
            submittersLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_CITATION) ) {
            citationLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_TIMEANDLOCATION) ) {
            timeAndLocationLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_FUNDING) ) {
            fundingLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PLATFORMS) ) {
            platformsLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_DIC)) {
            dicLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_TA) ) {
            taLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PH) ) {
            phLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_CO2) ) {
            co2Link.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PCO2A) ) {
            pco2aLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_PCO2D) ) {
            pco2dLink.setIcon(null);
        } else if ( section.equals(Constants.SECTION_GENERIC) ) {
            genericVariableLink.setIcon(null);
        }
    }

    // ex: removehighlight(section, "pill-warning"); will remove "pill-warning" style from the html element
    public void removehighlight(String section, String highlightStyle) {
        if (section.equals(Constants.SECTION_DOCUMENT)) {
            return;
        } else if ( section.equals(Constants.SECTION_INVESTIGATOR) ) {
            investigatorsLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_SUBMITTER) ) {
            submittersLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_CITATION) ) {
            citationLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_TIMEANDLOCATION) ) {
            timeAndLocationLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_FUNDING) ) {
            fundingLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_PLATFORMS) ) {
            platformsLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_DIC)) {
            dicLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_TA) ) {
            taLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_PH) ) {
            phLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_CO2) ) {
            co2Link.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_PCO2A) ) {
            pco2aLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_PCO2D) ) {
            pco2dLink.removeStyleName(highlightStyle);
        } else if ( section.equals(Constants.SECTION_GENERIC) ) {
            genericVariableLink.removeStyleName(highlightStyle);
        }
    }

    // ex: sethighlight(section, "pill-warning"); will add "pill-warning" style from the html element
    public void sethighlight(String section, String highlightStyle) {
        if (section.equals(Constants.SECTION_DOCUMENT)) {
            return;
        }
        navLinksMap.get(section).setStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_INVESTIGATOR) ) {
//            investigatorsLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_SUBMITTER) ) {
//            submittersLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_CITATION) ) {
//            citationLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_TIMEANDLOCATION) ) {
//            timeAndLocationLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_FUNDING) ) {
//            fundingLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_PLATFORMS) ) {
//            platformsLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_DIC)) {
//            dicLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_TA) ) {
//            taLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_PH) ) {
//            phLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_CO2) ) {
//            co2Link.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_PCO2A) ) {
//            pco2aLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_PCO2D) ) {
//            pco2dLink.addStyleName(highlightStyle);
//        } else if ( section.equals(Constants.SECTION_GENERIC) ) {
//            genericVariableLink.addStyleName(highlightStyle);
//        }

//        if ( section.equals(Constants.SECTION_INVESTIGATOR) ) {
//            investigatorsLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_SUBMITTER) ) {
//            submittersLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_CITATION) ) {
//            citationLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_TIMEANDLOCATION) ) {
//            timeAndLocationLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_FUNDING) ) {
//            fundingLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_PLATFORMS) ) {
//            platformsLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_DIC)) {
//            dicLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_TA) ) {
//            taLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_PH) ) {
//            phLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_PCO2A) ) {
//            pco2aLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_PCO2D) ) {
//            pco2dLink.addStyleName(highlightStyle);
//        }
//        if ( section.equals(Constants.SECTION_GENERIC) ) {
//            genericVariableLink.addStyleName(highlightStyle);
//        }

//        investigatorsLink.removeStyleName(highlightStyle);
//        submittersLink.removeStyleName(highlightStyle);
//        citationLink.removeStyleName(highlightStyle);
//        timeAndLocationLink.removeStyleName(highlightStyle);
//        fundingLink.removeStyleName(highlightStyle);
//        platformsLink.removeStyleName(highlightStyle);
//        dicLink.removeStyleName(highlightStyle);
//        taLink.removeStyleName(highlightStyle);
//        phLink.removeStyleName(highlightStyle);
//        pco2aLink.removeStyleName(highlightStyle);
//        pco2dLink.removeStyleName(highlightStyle);
//        genericVariableLink.removeStyleName(highlightStyle);


//        if (investigatorsLink.getIcon() == null ) {
//            investigatorsLink.addStyleName(highlightStyle);
//        }
//        if ( submittersLink.getIcon() == null ) {
//            submittersLink.addStyleName(highlightStyle);
//        }
//        if ( citationLink.getIcon() == null ) {
//            citationLink.addStyleName(highlightStyle);
//        }
//        if ( timeAndLocationLink.getIcon() == null ) {
//            timeAndLocationLink.addStyleName(highlightStyle);
//        }
//        if ( fundingLink.getIcon() == null ) {
//            fundingLink.addStyleName(highlightStyle);
//        }
//        if ( platformsLink.getIcon() == null ) {
//            platformsLink.addStyleName(highlightStyle);
//        }
//        if ( dicLink.getIcon() == null ) {
//            dicLink.addStyleName(highlightStyle);
//        }
//        if ( taLink.getIcon() == null ) {
//            taLink.addStyleName(highlightStyle);
//        }
//        if ( phLink.getIcon() == null ) {
//            phLink.addStyleName(highlightStyle);
//        }
//        if ( pco2aLink.getIcon() == null ) {
//            pco2aLink.addStyleName(highlightStyle);
//        }
//        if ( pco2dLink.getIcon() == null ) {
//            pco2dLink.addStyleName(highlightStyle);
//        }
//        if ( genericVariableLink.getIcon() == null ) {
//            genericVariableLink.addStyleName(highlightStyle);
//        }
    }
    public boolean isSufficientlyComplete() {
        // Miniumn for a complete document
        // at least one investigator must be included
        // every investigator must include a corresponding organization
        // dataSubmitter must be included
        // dataSubmitter must have a corresponding organization
        // title, abstract, startDate, endDate must be included
        // at least one non-standard variable, that is, a variable aside from "ta", "dic", "co2a", "co2d" and "ph", must be included
        // every non-standard variable must have a name attribute and have fullName defined
        if ( submittersLink.getIcon() == null ) {
            return false;
        }
        if (investigatorsLink.getIcon() == null ) {
            return false;
        }
        if ( citationLink.getIcon() == null ) {
            return false;
        }
        if ( timeAndLocationLink.getIcon() == null ) {
            return false;
        }
//        if ( platformsLink.getIcon() == null ) {
//            return false;
//        }
//        if ( genericVariableLink.getIcon() == null ) {
//            return false;
//        }
        return true;
    }

    public boolean isComplete() {
        if (investigatorsLink.getIcon() == null ) {
            return false;
        }
        if ( submittersLink.getIcon() == null ) {
            return false;
        }
        if ( citationLink.getIcon() == null ) {
            return false;
        }
        if ( timeAndLocationLink.getIcon() == null ) {
            return false;
        }
        if ( fundingLink.getIcon() == null ) {
            return false;
        }
        if ( platformsLink.getIcon() == null ) {
            return false;
        }
        if ( dicLink.getIcon() == null ) {
            return false;
        }
        if ( taLink.getIcon() == null ) {
            return false;
        }
        if ( phLink.getIcon() == null ) {
            return false;
        }
        if ( pco2aLink.getIcon() == null ) {
            return false;
        }
        if ( pco2dLink.getIcon() == null ) {
            return false;
        }
        return true;
    }
    public void removeCheckmarks() {
        investigatorsLink.setIcon(null);
        submittersLink.setIcon(null);
        citationLink.setIcon(null);
        timeAndLocationLink.setIcon(null);
        fundingLink.setIcon(null);
        platformsLink.setIcon(null);
        dicLink.setIcon(null);
        taLink.setIcon(null);
        phLink.setIcon(null);
        co2Link.setIcon(null);
        pco2aLink.setIcon(null);
        pco2dLink.setIcon(null);
        genericVariableLink.setIcon(null);
    }

    public void removeSectionHiglightStyle(String highlightStyle) {
        investigatorsLink.removeStyleName(highlightStyle);
        submittersLink.removeStyleName(highlightStyle);
        citationLink.removeStyleName(highlightStyle);
        timeAndLocationLink.removeStyleName(highlightStyle);
        fundingLink.removeStyleName(highlightStyle);
        platformsLink.removeStyleName(highlightStyle);
        dicLink.removeStyleName(highlightStyle);
        taLink.removeStyleName(highlightStyle);
        phLink.removeStyleName(highlightStyle);
        co2Link.removeStyleName(highlightStyle);
        pco2aLink.removeStyleName(highlightStyle);
        pco2dLink.removeStyleName(highlightStyle);
        genericVariableLink.removeStyleName(highlightStyle);
    }

   public void setMain(Widget widget) {
        main.clear();
        main.add(widget);
    }
    public Widget getMain() {
        return main.getWidget(0);
    }
    public void addUploadSuccess(Form.SubmitCompleteHandler handler) {
        uploadForm.addSubmitCompleteHandler(handler);
    }
    public void addUploadSubmitHandler(Form.SubmitHandler handler) {
        uploadForm.addSubmitHandler(handler);
    }

    public void resetFileForm() {
        uploadForm.reset();
    }
    public void setActive(String section, Composite panel) {
        setActive(section);
        setMain(panel);
    }
    public void setActive(String section) {
        OAPMetadataEditor.logToConsole("setActive section: " + section);
        if ( currentActiveSection != null ) {
            navLinksMap.get(currentActiveSection).setActive(false);
            currentActiveSection = null;
        }
        if ( section == null || section.isEmpty() ) {
            OAPMetadataEditor.logToConsole("#### section string to activate is " +
                    ( section == null ? "null" : "empty" ));
            return;
        }
        AnchorListItem activateLink = navLinksMap.get(section);
        if (activateLink != null) {
            activateLink.setActive(true);
            currentActiveSection = section;
        } else {
            OAPMetadataEditor.logToConsole("### NO link found for section: " + section);
        }
    }
    public String getActive() {
        if ( currentActiveSection != null ) {
            return currentActiveSection;
        }
        OAPMetadataEditor.logToConsole("Didn't find active section. Trying old way...");
        if ( investigatorsLink.isActive() ) return Constants.SECTION_INVESTIGATOR;
        if ( submittersLink.isActive() ) return Constants.SECTION_SUBMITTER;
        if ( citationLink.isActive() ) return Constants.SECTION_CITATION;
        if ( timeAndLocationLink.isActive() ) return Constants.SECTION_TIMEANDLOCATION;
        if ( fundingLink.isActive() ) return Constants.SECTION_FUNDING;
        if ( platformsLink.isActive() ) return Constants.SECTION_PLATFORMS;
        if ( dicLink.isActive() ) return Constants.SECTION_DIC;
        if ( taLink.isActive() ) return Constants.SECTION_TA;
        if ( phLink.isActive() ) return Constants.SECTION_PH;
        if ( pco2aLink.isActive() ) return Constants.SECTION_PCO2A;
        if ( pco2dLink.isActive() ) return Constants.SECTION_PCO2D;
        if ( genericVariableLink.isActive() ) return Constants.SECTION_GENERIC;
        return null;
    }

}